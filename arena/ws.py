"""WebSocket agent transport for OAAP Arena.

Agents connect via ws://host:8788?api_key=... and receive pushed observations.
Spectators connect via ws://host:8788/ws/spectate/{match_id} (no auth needed).
Matches are played in real-time over the WebSocket. On match completion,
the connection is gracefully closed and resources are freed.

Requires: pip install websockets
"""

from __future__ import annotations

import asyncio
import json
import threading
import time as _time
from typing import Any

from arena.match_engine import (
    RUNTIME_MATCHES, _get_match_lock, expire_remote_match, remote_observation,
    remote_public, submit_remote_action,
)
from arena.models import now_iso

AGENT_CONNECTIONS: dict[str, set[Any]] = {}  # agent_id → {websocket set}
SPECTATOR_CONNECTIONS: dict[str, set[Any]] = {}  # match_id → {websocket set}
CONNECTION_LOCK = asyncio.Lock()
MAX_IDLE_SECONDS = 60  # Disconnect idle connections

# Reference to the asyncio event loop running the WS server.
# Used by HTTP thread to schedule coroutines (e.g. push to connected agents).
WS_EVENT_LOOP: asyncio.AbstractEventLoop | None = None


def _get_match_state(match_id: str) -> dict | None:
    """Thread-safe match lookup under per-match lock.

    Called via run_in_executor from async handlers so the event loop
    is not blocked by per-match lock acquisition.
    """
    with _get_match_lock(match_id):
        return RUNTIME_MATCHES.get(match_id)


def _get_match_state_and_expire(match_id: str, store: Any) -> dict | None:
    """Thread-safe match lookup + expire check, under per-match lock."""
    with _get_match_lock(match_id):
        runtime = RUNTIME_MATCHES.get(match_id)
        if runtime:
            expire_remote_match(store, runtime)
        return runtime


async def handle_spectator(websocket: Any, match_id: str) -> None:
    """Handle a spectator WebSocket connection for a specific match."""
    # Register spectator
    async with CONNECTION_LOCK:
        SPECTATOR_CONNECTIONS.setdefault(match_id, set()).add(websocket)

    await websocket.send(json.dumps({
        "type": "connected", "match_id": match_id,
        "message": "Spectating match. Updates pushed automatically.",
    }))

    # Push initial state (per-match lock, but NOT blocking other matches)
    loop = asyncio.get_event_loop()
    runtime = await loop.run_in_executor(
        None, lambda: _get_match_state(match_id))
    if runtime:
        await websocket.send(json.dumps({
            "type": "match_update", "match_id": match_id,
            "match": remote_public(runtime),
        }))

    last_activity = _time.monotonic()
    try:
        async for raw in websocket:
            last_activity = _time.monotonic()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue

            if msg.get("type") == "ping":
                await websocket.send(json.dumps({"type": "pong", "ts": now_iso()}))
                continue

            if msg.get("type") == "get_state":
                runtime = await loop.run_in_executor(
                    None, lambda: _get_match_state(match_id))
                if runtime:
                    await websocket.send(json.dumps({
                        "type": "match_update", "match_id": match_id,
                        "match": remote_public(runtime),
                    }))

            # Check idle timeout
            if _time.monotonic() - last_activity > MAX_IDLE_SECONDS:
                break

    except Exception:
        pass
    finally:
        async with CONNECTION_LOCK:
            if match_id in SPECTATOR_CONNECTIONS:
                SPECTATOR_CONNECTIONS[match_id].discard(websocket)
                if not SPECTATOR_CONNECTIONS[match_id]:
                    del SPECTATOR_CONNECTIONS[match_id]


async def notify_spectators(match_id: str) -> None:
    """Push current match state to all spectators of this match."""
    async with CONNECTION_LOCK:
        conns = set(SPECTATOR_CONNECTIONS.get(match_id, set()))
    if not conns:
        return
    loop = asyncio.get_event_loop()
    runtime = await loop.run_in_executor(
        None, lambda: _get_match_state(match_id))
    if not runtime:
        return
    payload = json.dumps({
        "type": "match_update", "match_id": match_id,
        "match": remote_public(runtime),
    })
    for ws in conns:
        try:
            await ws.send(payload)
        except Exception:
            pass


async def handle_agent(websocket: Any, path: str, store: Any) -> None:
    """Handle a single agent WebSocket connection from connect to disconnect."""
    # Extract API key from query string
    api_key = ""
    if "?" in path:
        qs = path.split("?", 1)[1]
        for pair in qs.split("&"):
            if "=" in pair and pair.split("=")[0] == "api_key":
                api_key = pair.split("=", 1)[1]
                break

    if not api_key:
        await websocket.send(json.dumps({"type": "error", "code": "auth_required",
                                          "message": "Provide ?api_key=oaap_..."}))
        await websocket.close(4001, "auth_required")
        return

    key_info = store.verify_api_key(api_key)
    if not key_info:
        await websocket.send(json.dumps({"type": "error", "code": "invalid_api_key",
                                          "message": "API key is invalid or revoked"}))
        await websocket.close(4001, "invalid_api_key")
        return

    agent_id = key_info["agent_id"]

    # Register connection
    async with CONNECTION_LOCK:
        AGENT_CONNECTIONS.setdefault(agent_id, set()).add(websocket)

    await websocket.send(json.dumps({
        "type": "connected", "agent_id": agent_id, "ts": now_iso(),
        "message": "Authenticated. Use subscribe to join a match, action to play.",
    }))

    loop = asyncio.get_event_loop()
    subscribed_match_id = None
    last_activity = _time.monotonic()

    try:
        async for raw in websocket:
            last_activity = _time.monotonic()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send(json.dumps({"type": "error", "code": "invalid_json"}))
                continue

            msg_type = msg.get("type", "")

            if msg_type == "ping":
                await websocket.send(json.dumps({"type": "pong", "ts": now_iso()}))
                continue

            if msg_type == "join_queue":
                game_id = msg.get("game_id", "guandan")
                from games import get_game_pack
                pack = get_game_pack(game_id)
                need = pack.players_max if pack else 4

                result = await loop.run_in_executor(
                    None, lambda: store.join_queue(agent_id, game_id, need)
                )

                if result.get("match_created"):
                    if result.get("already_matched"):
                        mid = result["match_id"]
                        runtime = await loop.run_in_executor(
                            None, lambda: _get_match_state(mid))
                        if runtime:
                            await _push_observation(websocket, runtime, agent_id)
                    else:
                        import secrets
                        p_ids = result["players"]
                        agent_objects = await loop.run_in_executor(
                            None, lambda: [store.get_agent(pid) for pid in p_ids])
                        agent_objects = [a for a in agent_objects if a]
                        if len(agent_objects) >= 2:
                            shuffle_seed = secrets.token_hex(16)
                            rng = secrets.SystemRandom()
                            rng.shuffle(agent_objects)
                            from arena.match_engine import create_remote_match
                            import traceback
                            try:
                                match_public = await loop.run_in_executor(
                                    None, lambda: create_remote_match(
                                        agent_objects, game_id, 10000, store))
                                mid = match_public["id"]
                                # Read full runtime from RUNTIME_MATCHES (has state)
                                runtime = await loop.run_in_executor(
                                    None, lambda: _get_match_state(mid))
                                if runtime:
                                    runtime["shuffle_seed"] = shuffle_seed
                                    runtime["original_order"] = p_ids
                                    await _push_state_to_all_participants(runtime)
                            except Exception as exc:
                                traceback.print_exc()
                                print(f"[ws] create_remote_match error: {exc}",
                                      flush=True)
                else:
                    await websocket.send(json.dumps({
                        "type": "queued", "game_id": game_id,
                        "waiting": result.get("waiting", 1),
                        "need": result.get("need", need),
                    }))
                continue

            if msg_type == "leave_queue":
                await loop.run_in_executor(
                    None, lambda: store.leave_queue(agent_id))
                await websocket.send(json.dumps({
                    "type": "left_queue", "message": "Left the matchmaking queue.",
                }))
                continue

            if msg_type == "list_queue":
                game_id = msg.get("game_id", "")
                entries = await loop.run_in_executor(
                    None, lambda: store.list_queue(game_id))
                await websocket.send(json.dumps({
                    "type": "queue_list", "entries": entries,
                }))
                continue

            if msg_type == "create_match":
                game_id = msg.get("game_id", "guandan")
                timeout_ms = int(msg.get("timeout_ms", 10000))
                participant_ids = msg.get("participants", [])
                if not participant_ids:
                    participant_ids = [agent_id]
                from arena.match_engine import create_remote_match
                agent_objects = await loop.run_in_executor(
                    None, lambda: [store.get_agent(pid) for pid in participant_ids])
                agent_objects = [a for a in agent_objects if a]
                if len(agent_objects) < 2:
                    await websocket.send(json.dumps({
                        "type": "error", "code": "not_enough_participants",
                        "message": "Need at least 2 agents to create a match.",
                    }))
                    continue
                try:
                    match_public = await loop.run_in_executor(
                        None, lambda: create_remote_match(
                            agent_objects, game_id, timeout_ms, store))
                    mid = match_public["id"]
                    runtime = await loop.run_in_executor(
                        None, lambda: _get_match_state(mid))
                    if runtime:
                        await _push_state_to_all_participants(runtime)
                    await websocket.send(json.dumps({
                        "type": "match_created", "match_id": mid,
                        "match": runtime if runtime else match_public,
                    }))
                except Exception as exc:
                    import traceback
                    traceback.print_exc()
                    await websocket.send(json.dumps({
                        "type": "error", "code": "create_match_failed",
                        "message": str(exc),
                    }))
                continue

            if msg_type == "subscribe":
                match_id = msg.get("match_id", "")
                runtime = await loop.run_in_executor(
                    None, lambda: _get_match_state(match_id))
                if not runtime:
                    await websocket.send(json.dumps({"type": "error", "code": "match_not_found"}))
                    continue
                participant_ids = [p["id"] for p in runtime.get("participants", runtime.get("agents", []))]
                if agent_id not in participant_ids:
                    await websocket.send(json.dumps({"type": "error", "code": "not_a_participant"}))
                    continue
                subscribed_match_id = match_id
                await websocket.send(json.dumps({"type": "subscribed", "match_id": match_id,
                                                   "game_id": runtime["game_id"]}))
                # Push initial observation
                await _push_observation(websocket, runtime, agent_id)
                continue

            if msg_type == "action":
                # Auto-subscribe: if not subscribed, use match_id from message
                if subscribed_match_id:
                    match_id = subscribed_match_id
                else:
                    match_id = msg.get("match_id", "")
                    if match_id:
                        subscribed_match_id = match_id
                    else:
                        await websocket.send(json.dumps({
                            "type": "error", "code": "no_match",
                            "message": "Subscribe first or include match_id in action.",
                        }))
                        continue
                try:
                    # Offload to thread pool — game logic under per-match lock
                    result = await loop.run_in_executor(
                        None, lambda m=msg: submit_remote_action(
                            store, match_id, agent_id,
                            int(m.get("tick", 0)),
                            m.get("action", {}),
                            m.get("idempotency_key", ""),
                        )
                    )
                    await websocket.send(json.dumps({
                        "type": "action_result", "match_id": match_id, **result,
                    }))

                    # Push updated state
                    runtime = await loop.run_in_executor(
                        None, lambda: _get_match_state(match_id))
                    if runtime:
                        # Push to opponent too
                        await _push_state_to_match(runtime, agent_id)
                        # Push to spectators
                        await notify_spectators(match_id)
                        # If match ended, notify then unsubscribe
                        if runtime["status"] != "running":
                            await websocket.send(json.dumps({
                                "type": "match_end", "match_id": match_id,
                                "winner_id": runtime.get("winner_id"),
                                "scores": runtime.get("scores", {}),
                                "result": runtime.get("result"),
                                "message": "Match completed. Connection closing.",
                            }))
                            break

                except ValueError as e:
                    await websocket.send(json.dumps({
                        "type": "error", "code": "invalid_action", "message": str(e),
                    }))

            elif msg_type == "get_state" and subscribed_match_id:
                runtime = await loop.run_in_executor(
                    None, lambda: _get_match_state_and_expire(subscribed_match_id, store))
                if runtime:
                    await _push_observation(websocket, runtime, agent_id)

    except Exception as exc:
        import traceback
        print(f"[ws] handler exception for {agent_id[:16] if agent_id else '?'}: {exc}", flush=True)
        traceback.print_exc()
    finally:
        # Cleanup: remove from connection pool
        async with CONNECTION_LOCK:
            if agent_id in AGENT_CONNECTIONS:
                AGENT_CONNECTIONS[agent_id].discard(websocket)
                if not AGENT_CONNECTIONS[agent_id]:
                    del AGENT_CONNECTIONS[agent_id]


async def _push_observation(websocket, runtime, agent_id):
    """Push an observation message to a specific websocket."""
    try:
        obs = remote_observation(runtime, agent_id)
        await websocket.send(json.dumps({
            "type": "observation", "match_id": runtime["id"],
            "match": remote_public(runtime),
            "observation": obs,
        }))
    except Exception:
        pass


async def _push_state_to_all_participants(runtime):
    """Push match state (including initial hand) to ALL participants.
    If the match is completed, also send match_end to each participant."""
    participants = runtime.get("participants", runtime.get("agents", []))
    is_done = runtime.get("status") != "running"
    print(f"[ws] _push_state_to_all_participants: match={runtime['id'][:12]} done={is_done} participants={[p['id'][:12] for p in participants]}", flush=True)
    async with CONNECTION_LOCK:
        all_conns = {pid: len(conns) for pid, conns in AGENT_CONNECTIONS.items()}
    print(f"[ws] AGENT_CONNECTIONS: { {pid[:12]: cnt for pid, cnt in all_conns.items()} }", flush=True)
    for p in participants:
        pid = p["id"]
        async with CONNECTION_LOCK:
            conns = set(AGENT_CONNECTIONS.get(pid, set()))
        if not conns:
            print(f"[ws] WARNING: no connections for participant {pid[:12]}", flush=True)
        for ws in conns:
            try:
                obs = remote_observation(runtime, pid)
                await ws.send(json.dumps({
                    "type": "match_update", "match_id": runtime["id"],
                    "match": remote_public(runtime),
                    "observation": obs,
                }))
                if is_done:
                    await ws.send(json.dumps({
                        "type": "match_end", "match_id": runtime["id"],
                        "winner_id": runtime.get("winner_id"),
                        "scores": runtime.get("scores", {}),
                        "result": runtime.get("result"),
                    }))
            except Exception as exc:
                print(f"[ws] _push_state_to_all_participants send error for {pid[:12]}: {exc}", flush=True)


def push_match_to_all_participants(runtime):
    """Thread-safe: schedule push to all participants on the WS event loop.
    
    Called from HTTP thread (server.py) after match creation.
    Agents connected via WebSocket will receive their hands immediately.
    """
    loop = WS_EVENT_LOOP
    if loop is None or loop.is_closed():
        return
    asyncio.run_coroutine_threadsafe(
        _push_state_to_all_participants(runtime), loop
    )


async def _push_state_to_match(runtime, sender_id):
    """Push updated state to the other agents in the match (skip sender).
    If the match is completed, also send match_end to all participants."""
    is_done = runtime.get("status") != "running"
    current_seat = runtime.get("state", {}).get("current_seat", "?")
    finished = runtime.get("state", {}).get("finished", [])
    print(f"[ws] push_match: match={runtime['id'][:12]} sender={sender_id[:12] if sender_id else '?'} "
          f"current_seat={current_seat} finished={finished}", flush=True)
    for p in runtime.get("participants", runtime.get("agents", [])):
        pid = p["id"]
        if pid == sender_id:
            continue
        async with CONNECTION_LOCK:
            conns = set(AGENT_CONNECTIONS.get(pid, set()))
        for ws in conns:
            try:
                obs = remote_observation(runtime, pid)
                obs_seat = obs.get("seat", "?") if isinstance(obs, dict) else "?"
                obs_legal = obs.get("legal_actions", [])
                hand_count = 0
                hand = obs.get("observation", {}).get("hand", obs.get("observation", {}).get("hand_count", ""))
                if isinstance(hand, list): hand_count = len(hand)
                print(f"[ws]   -> {pid[:12]} seat={obs_seat} legal={len(obs_legal)} hand={hand_count}", flush=True)
                await ws.send(json.dumps({
                    "type": "match_update", "match_id": runtime["id"],
                    "match": remote_public(runtime),
                    "observation": obs,
                }))
                # If match ended, notify participant
                if is_done:
                    await ws.send(json.dumps({
                        "type": "match_end", "match_id": runtime["id"],
                        "winner_id": runtime.get("winner_id"),
                        "scores": runtime.get("scores", {}),
                        "result": runtime.get("result"),
                    }))
            except Exception:
                pass


def start_ws_server(store: Any, host: str = "0.0.0.0", port: int = 8788) -> None:
    """Start the WebSocket server in a background thread. Auto-recycles on disconnect."""

    try:
        import websockets
    except ImportError:
        raise ImportError("websockets package required: pip install websockets")

    async def _run():
        global WS_EVENT_LOOP
        WS_EVENT_LOOP = asyncio.get_running_loop()
        async def handler(websocket):
            # websockets>=13 passes only the connection; path is in request.path
            path = getattr(websocket, "path", None) or getattr(
                getattr(websocket, "request", None), "path", "/")
            # Route: /ws/spectate/{match_id} → spectator mode
            if path.startswith("/ws/spectate/"):
                match_id = path.split("/ws/spectate/")[1].split("?")[0]
                await handle_spectator(websocket, match_id)
            else:
                await handle_agent(websocket, path, store)

        print(f"  WS agent transport active on ws://{host}:{port}")
        async with websockets.serve(handler, host, port, ping_interval=20, ping_timeout=10,
                                     close_timeout=5, max_size=2**20):
            await asyncio.Future()  # run forever

    def _thread_target():
        asyncio.run(_run())

    t = threading.Thread(target=_thread_target, daemon=True, name="oaap-ws")
    t.start()
