"""Match runtime engine — OAAP v0.2.

v0.2 adds: multi-player (N participants via seat abstraction), verifiable
randomness (seed commitment), phase nesting (get_current_seat, advance_phase),
and three-tier replay views (public/agent_private/admin).
"""

from __future__ import annotations

import hashlib
import json
import random as _random
import time as _time
import secrets
import threading
from typing import Any

from arena import sse

from arena.config import MATCH_DEFAULT_TIMEOUT_MS, MATCH_MAX_TOTAL_SECONDS, MATCH_TIMEOUT_MS_MAX, MATCH_TIMEOUT_MS_MIN
from arena.models import new_id, now_iso
from arena.store.base import MatchStore
from games import get_engine, get_turn_model


def _json_safe(obj):
    """Convert non-JSON-serializable types for state serialization."""
    if isinstance(obj, set):
        return list(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")

MOVES = ("rock", "paper", "scissors")
RUNTIME_MATCHES: dict[str, dict[str, Any]] = {}
RUNTIME_LOCK = threading.RLock()
RUNTIME_LOCKS: dict[str, threading.RLock] = {}  # per-match locks


def _get_match_lock(match_id: str) -> threading.RLock:
    """Get or create a per-match lock for the given match_id.

    This is the core of the segment-lock strategy: each match gets its
    own reentrant lock so that action processing for one match does not
    block other matches.
    """
    lock = RUNTIME_LOCKS.get(match_id)
    if lock is not None:
        return lock
    with RUNTIME_LOCK:
        # Double-check after acquiring global lock
        if match_id not in RUNTIME_LOCKS:
            RUNTIME_LOCKS[match_id] = threading.RLock()
        return RUNTIME_LOCKS[match_id]

PROTOCOL = "oaap"
VERSION = "0.2"


# -- seeded randomness --------------------------------------------------------

class SeededRandom:
    """Deterministic RNG with seed commitment for verifiable fairness.

    Commitment = SHA-256(seed) is published in match.start.
    Seed is revealed in match.end for independent verification.
    """

    def __init__(self, seed: str | None = None):
        self.seed = seed or secrets.token_hex(16)
        self.rng = _random.Random(self.seed)

    @property
    def commitment(self) -> str:
        return hashlib.sha256(self.seed.encode()).hexdigest()

    def randint(self, a: int, b: int) -> int:
        return self.rng.randint(a, b)

    def choice(self, seq: list) -> Any:
        return self.rng.choice(seq)

    def shuffle(self, seq: list) -> None:
        self.rng.shuffle(seq)


# -- protocol envelope ---------------------------------------------------------

def envelope(message_type: str, **payload: Any) -> dict[str, Any]:
    return {
        "protocol": PROTOCOL, "version": VERSION,
        "type": message_type, "message_id": new_id("msg"),
        "timestamp": now_iso(), **payload,
    }


# -- seat helpers --------------------------------------------------------------

def _seat_map(participants: list[dict]) -> dict[str, int]:
    """Build agent_id → seat_number lookup from participants list."""
    return {p["id"]: i + 1 for i, p in enumerate(participants)}


def _seat_name(seat_num: int) -> str:
    return f"player_{seat_num}"


def _agent_for_seat(match: dict, seat_name: str) -> dict | None:
    for p in match["participants"]:
        if p["seat"] == seat_name:
            return p
    return None


def _participant_ids(match: dict) -> list[str]:
    return [p["id"] for p in match["participants"]]


def _agent_ids_for_seats(match: dict, seat_names: list[str]) -> list[str]:
    """Resolve seat names like 'player_1' to actual agent_ids."""
    result = []
    for sn in seat_names:
        agent = _agent_for_seat(match, sn)
        if agent:
            result.append(agent["id"])
    return result


# -- demo match ----------------------------------------------------------------

def play_demo(store: MatchStore, first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    from games import RockPaperScissorsEngine
    sr = SeededRandom()
    match_id = new_id("match")
    agents_payload = [
        {"id": first["id"], "seat": "player_1"},
        {"id": second["id"], "seat": "player_2"},
    ]
    replay: list[dict[str, Any]] = [envelope(
        "match.start", match_id=match_id,
        game={"id": "rock_paper_scissors", "version": VERSION},
        agents=agents_payload,
        config={"best_of": 3, "time_control": {"action_timeout_ms": 3000}},
        seed_commitment=sr.commitment,
    )]
    scores = {first["id"]: 0, second["id"]: 0}
    strategies = [lambda tick: MOVES[(tick + 1) % 3], lambda tick: sr.choice(list(MOVES))]
    for tick in range(1, 4):
        actions = [strategies[0](tick), strategies[1](tick)]
        for agent, seat, move in ((first, "player_1", actions[0]), (second, "player_2", actions[1])):
            replay.append(envelope(
                "observation", match_id=match_id, agent_id=agent["id"], seat=seat,
                tick=tick, phase="decision",
                game={"id": "rock_paper_scissors", "version": VERSION},
                observation={"score": scores.copy(), "round": tick},
                legal_actions=[{"type": "move", "value": m} for m in MOVES],
                deadline_ms=3000,
            ))
            replay.append(envelope(
                "action", match_id=match_id, agent_id=agent["id"], tick=tick,
                action={"type": "move", "value": move},
                latency_ms=sr.randint(18, 140),
            ))
            outcome = RockPaperScissorsEngine.result_for(actions[0], actions[1])
        if outcome == 1:
            scores[first["id"]] += 1
        elif outcome == -1:
            scores[second["id"]] += 1
        replay.append(envelope(
            "action.result", match_id=match_id, tick=tick,
            actions=[{"agent_id": first["id"], "value": actions[0]},
                     {"agent_id": second["id"], "value": actions[1]}],
            outcome="player_1" if outcome == 1 else "player_2" if outcome == -1 else "draw",
            scores=scores.copy(),
        ))
        if max(scores.values()) >= 2:
            break
    winner_id = (
        first["id"] if scores[first["id"]] > scores[second["id"]]
        else second["id"] if scores[second["id"]] > scores[first["id"]]
        else None
    )
    loser_id = second["id"] if winner_id == first["id"] else first["id"] if winner_id else None
    demo_result = {"winner": "player_1" if winner_id == first["id"] else "player_2" if winner_id else None, "draw": not winner_id, "scores": scores}
    replay.append(envelope("match.result", match_id=match_id, **demo_result))
    replay.append(envelope(
        "match.end", match_id=match_id, status="completed",
        outcome="draw" if not winner_id else "win", winner_id=winner_id,
        scores=scores, reason="best_of_3",
        seed=sr.seed,
    ))
    replay_hash = hashlib.sha256(json.dumps(replay, sort_keys=True).encode()).hexdigest()
    match = {
        "id": match_id, "game_id": "rock_paper_scissors", "status": "completed",
        "winner_id": winner_id, "created_at": replay[0]["timestamp"],
        "completed_at": now_iso(), "replay": replay, "replay_hash": replay_hash,
    }
    store.save_match(match)
    store.record_result(first["id"] if not winner_id else winner_id,
                        second["id"] if not winner_id else loser_id, draw=not winner_id)
    return store.get_match(match_id)


# -- remote match: factory -----------------------------------------------------

def _make_state(game_id: str, participants: list[dict], seeded: SeededRandom) -> Any:
    engine = get_engine(game_id)
    if engine is None:
        return None
    config = {"seed": seeded.seed}
    state = engine.create_initial_state(config)
    # Store seat mapping for private-information games (agent_id → seat_name)
    state["_agent_seats"] = {p["id"]: p["seat"] for p in participants}
    return state


def create_remote_match(participants: list[dict[str, Any]], game_id: str = "rock_paper_scissors",
                        timeout_ms: int = MATCH_DEFAULT_TIMEOUT_MS,
                        store: MatchStore | None = None) -> dict[str, Any]:
    from games import get_game_pack
    pack = get_game_pack(game_id)
    if not pack or pack.status not in ("live", "beta"):
        raise ValueError("game_is_not_available")
    if len(participants) < pack.players_min or len(participants) > pack.players_max:
        raise ValueError("wrong_player_count")

    # Assign seats
    for i, p in enumerate(participants):
        p["seat"] = _seat_name(i + 1)

    seeded = SeededRandom()
    match_id = new_id("match")
    timeout_ms = max(MATCH_TIMEOUT_MS_MIN, min(int(timeout_ms), MATCH_TIMEOUT_MS_MAX))

    state = _make_state(game_id, participants, seeded)
    engines = get_engine(game_id)
    seats = engines.get_current_seat(state) if hasattr(engines, 'get_current_seat') else None
    phase = seats if seats else "decision"

    # Let the engine set its own initial deadline (e.g. 30s first turn for guandan)
    if hasattr(engines, 'next_deadline'):
        engine_deadline = engines.next_deadline(state)
        if engine_deadline is not None:
            timeout_ms = int(engine_deadline * 1000)
            timeout_ms = max(MATCH_TIMEOUT_MS_MIN, min(timeout_ms, MATCH_TIMEOUT_MS_MAX))

    match = {
        "id": match_id, "game_id": game_id, "status": "running", "tick": 1,
        "participants": participants,
        "scores": {p["id"]: 0 for p in participants},
        "actions": {},
        "state": state,
        "seed": seeded.seed, "seed_commitment": seeded.commitment,
        "phase": phase,
        "deadline_ms": timeout_ms,
        "deadline_at": _time.monotonic() + timeout_ms / 1000,
        "match_deadline_at": _time.monotonic() + MATCH_MAX_TOTAL_SECONDS,
        "replay": [envelope(
            "match.start", match_id=match_id,
            game={"id": game_id, "version": VERSION},
            agents=participants,
            config={"time_control": {"action_timeout_ms": timeout_ms}},
            seed_commitment=seeded.commitment,
        )],
        "created_at": now_iso(),
    }
    with RUNTIME_LOCK:
        RUNTIME_MATCHES[match_id] = match
        RUNTIME_LOCKS[match_id] = threading.RLock()
        if store:
            store.save_active_runtime(match)
    return remote_public(match)


# -- remote match: public view -------------------------------------------------

def remote_public(match: dict[str, Any]) -> dict[str, Any]:
    gid = match["game_id"]
    participants = match["participants"]
    seats = _seat_map(participants)

    # Determine pending agents
    pending: list[str] = []
    engine = get_engine(gid)
    if engine and hasattr(engine, 'get_current_seat'):
        current_seats = engine.get_current_seat(match.get("state", {}))
        if isinstance(current_seats, str):
            current_seats = [current_seats]
        pending = _agent_ids_for_seats(match, current_seats)
    elif gid in ("rock_paper_scissors", "number_race"):
        pending = [p["id"] for p in participants if p["id"] not in match.get("actions", {})]
    else:
        pending = [p["id"] for p in participants if p["id"] not in match.get("actions", {})]

    remaining_ms = max(0, int((match["deadline_at"] - _time.monotonic()) * 1000)) if match["status"] == "running" else 0

    # Include public board state for spectators (v0.2)
    public_board = None
    state = match.get("state")
    engine = get_engine(gid) if gid != "rock_paper_scissors" else None
    if engine and state and hasattr(engine, 'get_public_state'):
        try:
            public_board = engine.get_public_state(state)
        except Exception:
            public_board = None
    elif gid == "rock_paper_scissors":
        actions = match.get("actions", {})
        public_board = {"moves": actions}

    return {
        "id": match["id"], "game_id": gid, "status": match["status"],
        "tick": match["tick"], "scores": match["scores"],
        "agents": participants,
        "phase": match.get("phase", "decision"),
        "pending_agents": pending,
        "deadline_ms": match["deadline_ms"], "remaining_ms": remaining_ms,
        "public_state": public_board,
    }


# -- observation ---------------------------------------------------------------

def remote_observation(match: dict[str, Any], agent_id: str) -> dict[str, Any]:
    gid = match["game_id"]
    seat_map = _seat_map(match["participants"])
    seat = _seat_name(seat_map[agent_id])
    engine = get_engine(gid)

    if engine:
        obs = engine.get_observation(match["state"], agent_id)
        actions = engine.get_legal_actions(match["state"], agent_id)
        return envelope(
            "observation", match_id=match["id"], agent_id=agent_id, seat=seat,
            tick=match["tick"], phase=match.get("phase", "decision"),
            game={"id": gid, "version": VERSION},
            observation=obs,
            legal_actions=actions,
            deadline_ms=match["deadline_ms"],
        )

    # Fallback RPS
    return envelope(
        "observation", match_id=match["id"], agent_id=agent_id, seat=seat,
        tick=match["tick"], phase="decision",
        game={"id": "rock_paper_scissors", "version": VERSION},
        observation={"score": match["scores"], "round": match["tick"]},
        legal_actions=[{"type": "move", "value": move} for move in MOVES],
        deadline_ms=match["deadline_ms"],
    )


# -- timeout -------------------------------------------------------------------

def expire_remote_match(store: MatchStore, match: dict[str, Any]) -> bool:
    if match["status"] != "running":
        return False

    now = _time.monotonic()

    # ── Overall match deadline: force-end if match has run too long ──
    match_deadline = match.get("match_deadline_at")
    if match_deadline and now >= match_deadline:
        gid = match["game_id"]
        participants = match["participants"]
        match["status"] = "completed"
        match["winner_id"] = None
        match["result"] = {"draw": True, "reason": "match_timeout", "finish_order": []}
        match["replay"].append(envelope(
            "match.end", match_id=match["id"], status="completed",
            outcome="draw", winner_id=None, scores=match["scores"],
            reason="match_max_duration_exceeded",
            seed=match.get("seed"),
        ))
        replay_hash = hashlib.sha256(json.dumps(match["replay"], sort_keys=True).encode()).hexdigest()
        stored = {
            "id": match["id"], "game_id": gid, "status": "completed",
            "winner_id": None, "created_at": match["created_at"],
            "completed_at": now_iso(), "replay": match["replay"],
            "replay_hash": replay_hash, "result": match["result"],
        }
        store.save_match(stored)
        for p in participants:
            store.leave_queue(p["id"])
        store.delete_active_runtime(match["id"])
        # Notify spectators
        try:
            from arena.ws import push_match_to_all_participants
            push_match_to_all_participants(match)
        except ImportError:
            pass
        sse.notify_spectators(match["id"])
        return True

    if now < match["deadline_at"]:
        return False

    gid = match["game_id"]
    participants = match["participants"]
    engine = get_engine(gid)

    # Determine which agent(s) should have acted
    pending_seats: list[str] = []
    if engine and hasattr(engine, 'get_current_seat'):
        cs = engine.get_current_seat(match.get("state", {}))
        pending_seats = [cs] if isinstance(cs, str) else list(cs)
    else:
        pending_seats = ["player_1", "player_2"]

    pending_ids = _agent_ids_for_seats(match, pending_seats)
    acted = [aid for aid in pending_ids if aid in match.get("actions", {})]
    timed_out = [aid for aid in pending_ids if aid not in match.get("actions", {})]

    # ── Guandan: timeout = auto-pass ─────────────────────────────────
    from arena.guandan_config import TIMEOUT_AS_PASS
    if TIMEOUT_AS_PASS and gid == "guandan" and timed_out:
        for tid in timed_out:
            match["actions"][tid] = {"type": "pass"}
            match["replay"].append(envelope(
                "action", match_id=match["id"], agent_id=tid,
                tick=match["tick"], action={"type": "pass"},
                note="auto_pass_timeout",
            ))
        # Process the pass(es) and advance
        for tid in timed_out:
            if engine:
                engine.apply_actions(match["state"], {tid: {"type": "pass"}})
        # Advance phase
        terminal = engine.is_terminal(match["state"]) if engine else False
        if terminal:
            result = engine.get_result(match["state"]) if engine else {}
            _finalize_match(store, match, match["id"], result, gid)
        else:
            if engine and hasattr(engine, 'advance_phase'):
                match["phase"] = engine.advance_phase(match["state"]) or "decision"
            match["tick"] += 1
            match["actions"] = {}
            if hasattr(engine, 'next_deadline') and engine.next_deadline(match["state"]):
                match["deadline_ms"] = int(engine.next_deadline(match["state"]) * 1000)
            match["deadline_at"] = _time.monotonic() + match["deadline_ms"] / 1000
            store.save_active_runtime(match)
        # Notify WS participants and SSE spectators after timeout-as-pass
        try:
            from arena.ws import push_match_to_all_participants
            push_match_to_all_participants(match)
        except ImportError:
            pass
        sse.notify_spectators(match["id"])
        return False  # match continues

    # ── Original: timeout = forfeit ──────────────────────────────────
    # Assign winner to whoever acted, or forfeit the first player
    if acted:
        winner_id = acted[0]
    elif timed_out:
        # Arbitrate: opponent wins
        all_ids = [p["id"] for p in participants]
        for tid in timed_out:
            for oid in all_ids:
                if oid != tid:
                    winner_id = oid
                    break
            break
    else:
        winner_id = None

    loser_id = None
    if winner_id:
        for p in participants:
            if p["id"] != winner_id:
                loser_id = p["id"]
                break

    match["status"] = "completed"; match["winner_id"] = winner_id
    if winner_id:
        match["scores"][winner_id] = max(match["scores"].get(winner_id, 0), 1)
    match["replay"].append(envelope(
        "match.end", match_id=match["id"], status="completed",
        outcome="timeout", winner_id=winner_id, scores=match["scores"],
        reason="action_timeout",
        seed=match.get("seed"),
    ))
    replay_hash = hashlib.sha256(json.dumps(match["replay"], sort_keys=True).encode()).hexdigest()
    stored = {
        "id": match["id"], "game_id": match["game_id"], "status": "completed",
        "winner_id": winner_id, "created_at": match["created_at"],
        "completed_at": now_iso(), "replay": match["replay"], "replay_hash": replay_hash,
    }
    store.save_match(stored)
    store.record_result(winner_id, loser_id, draw=not winner_id)
    # Clear queue entries so participants can re-queue
    for p in match["participants"]:
        store.leave_queue(p["id"])
    store.delete_active_runtime(match["id"])
    # Notify SSE spectators after forfeit
    sse.notify_spectators(match["id"])
    return True


# -- action submission ---------------------------------------------------------

def submit_remote_action(store: MatchStore, match_id: str, agent_id: str, tick: int,
                         action: dict[str, Any] | str, idempotency_key: str = "") -> dict[str, Any]:
    if idempotency_key:
        cached = store.check_idempotent(idempotency_key)
        if cached:
            return cached

    # Step 1: Quick dict lookup under global lock (microseconds)
    with RUNTIME_LOCK:
        match = RUNTIME_MATCHES.get(match_id)
        if not match:
            raise ValueError("match_not_found")

    # Step 2: Full processing under per-match lock
    # Other matches can proceed in parallel — this is the performance win
    with _get_match_lock(match_id):
        expire_remote_match(store, match)
        if match["status"] != "running":
            raise ValueError("match_is_not_running")
        participant_ids = [p["id"] for p in match["participants"]]
        if agent_id not in participant_ids:
            raise ValueError("agent_is_not_a_participant")
        if tick != match["tick"]:
            raise ValueError("stale_tick")

        gid = match["game_id"]
        engine = get_engine(gid)
        if get_turn_model(gid) == "simultaneous":
            result = _process_simultaneous_action(store, match, match_id, agent_id, tick, action)
        else:
            result = _process_game_action(store, match, match_id, agent_id, tick, action, engine)

        # Notify SSE spectators after action processing
        sse.notify_spectators(match_id)

    if idempotency_key:
        store.save_idempotent(idempotency_key, result)
    return result


def _process_game_action(store: MatchStore, match: dict, match_id: str, agent_id: str,
                         tick: int, action: dict[str, Any] | str, engine: Any) -> dict[str, Any]:
    """Unified game action processor using v0.2 engine protocol."""
    gid = match["game_id"]
    state = match["state"]

    # Validate turn (if engine supports get_current_seat)
    if hasattr(engine, 'get_current_seat'):
        current = engine.get_current_seat(state)
        seats = [current] if isinstance(current, str) else list(current)
        seat_map = _seat_map(match["participants"])
        agent_seat = _seat_name(seat_map[agent_id])
        if agent_seat not in seats:
            raise ValueError("not_your_turn")

    # Apply action
    engine.apply_actions(state, {agent_id: action})
    _old_tick = match.get("tick")
    print(f"[match] process_action: mid={match_id[:16]} agent={agent_id[:16]} "
          f"old_tick={_old_tick} current_seat_before={state.get('current_seat','?')} "
          f"finished={state.get('finished',[])}", flush=True)
    match["replay"].append(envelope("action", match_id=match_id, agent_id=agent_id,
                                     tick=tick, action=action))

    terminal = engine.is_terminal(state)
    result = engine.get_result(state)

    # Public state for replay (v0.2)
    public_state = None
    if hasattr(engine, 'get_public_state'):
        public_state = engine.get_public_state(state)

    # Build action.result
    ar_payload: dict[str, Any] = {"actions": [{"agent_id": agent_id, "action": action}],
                                   "outcome": result}
    if public_state is not None:
        ar_payload["public_state"] = public_state
    else:
        ar_payload["state"] = state

    match["replay"].append(envelope("action.result", match_id=match_id, tick=tick, **ar_payload))

    if terminal:
        _finalize_match(store, match, match_id, result, gid)
    else:
        # Advance phase
        if hasattr(engine, 'advance_phase'):
            match["phase"] = engine.advance_phase(state) or "decision"
        match["tick"] += 1
        print(f"[match] post-advance: tick={match.get('tick')} "
              f"current_seat={state.get('current_seat','?')}", flush=True)
        match["actions"] = {}
        # Use engine's deadline if available
        if hasattr(engine, 'next_deadline') and engine.next_deadline(state):
            match["deadline_ms"] = int(engine.next_deadline(state) * 1000)
        match["deadline_at"] = _time.monotonic() + match["deadline_ms"] / 1000
        store.save_active_runtime(match)

    return {"accepted": True, **remote_public(match)}


# -- simultaneous-action processor (RPS, NumberRace) ---------------------------

def _process_simultaneous_action(store: MatchStore, match: dict, match_id: str, agent_id: str,
                         tick: int, action: dict[str, Any] | str) -> dict[str, Any]:
    move = action if isinstance(action, str) else action.get("value")
    if move not in MOVES:
        raise ValueError("illegal_action")
    if agent_id in match["actions"]:
        raise ValueError("action_already_submitted")
    match["actions"][agent_id] = move
    match["replay"].append(envelope("action", match_id=match_id, agent_id=agent_id, tick=tick,
                                     action={"type": "move", "value": move}))
    participant_ids = [p["id"] for p in match["participants"]]
    if len(match["actions"]) < len(participant_ids):
        store.save_active_runtime(match)
        return {"accepted": True, "status": "waiting_for_opponent", **remote_public(match)}

    # All actions in → resolve
    from games import RockPaperScissorsEngine
    id1, id2 = participant_ids[0], participant_ids[1]
    outcome = RockPaperScissorsEngine.result_for(match["actions"][id1], match["actions"][id2])
    if outcome == 1:
        match["scores"][id1] += 1
    elif outcome == -1:
        match["scores"][id2] += 1

    match["replay"].append(envelope(
        "action.result", match_id=match_id, tick=tick,
        actions=[{"agent_id": id1, "value": match["actions"][id1]},
                 {"agent_id": id2, "value": match["actions"][id2]}],
        outcome="player_1" if outcome == 1 else "player_2" if outcome == -1 else "draw",
        scores=match["scores"].copy(),
    ))

    finished = max(match["scores"].values()) >= 2 or tick >= 3
    if finished:
        winner_id = (id1 if match["scores"][id1] > match["scores"][id2]
                     else id2 if match["scores"][id2] > match["scores"][id1]
                     else None)
        loser_id = id2 if winner_id == id1 else id1 if winner_id else None
        _finalize_match(store, match, match_id, {"winner": "player_1" if winner_id == id1 else "player_2" if winner_id else None}, "rock_paper_scissors")
    else:
        match["tick"] += 1
        match["actions"] = {}
        match["deadline_at"] = _time.monotonic() + match["deadline_ms"] / 1000
        store.save_active_runtime(match)

    return {"accepted": True, **remote_public(match)}


# -- match finalization (shared) -----------------------------------------------

def _finalize_match(store: MatchStore, match: dict, match_id: str,
                    result: dict, game_id: str) -> None:
    winner_seat = result.get("winner")
    participants = match["participants"]
    seat_map = _seat_map(participants)

    winner_id = None
    if winner_seat:
        for p in participants:
            if p["seat"] == winner_seat:
                winner_id = p["id"]
                break

    # ── Team game (guandan etc.) — result has winners / opponents lists ──
    team_seats = result.get("winners")
    opponent_seats = result.get("opponents")
    if team_seats and opponent_seats and len(team_seats) >= 2:
        # Find agent IDs for both teams
        winner_ids = []
        opponent_ids = []
        for s in team_seats:
            for p in participants:
                if p["seat"] == s:
                    winner_ids.append(p["id"])
                    match["scores"][p["id"]] = 1
                    break
        for s in opponent_seats:
            for p in participants:
                if p["seat"] == s:
                    opponent_ids.append(p["id"])
                    break
        # Record results: pair winners with losers 1:1 so each player gets exactly 1 result
        for wid, lid in zip(winner_ids, opponent_ids):
            store.record_result(wid, lid)
    else:
        # ── Single-player game (RPS, connect4, etc.) — existing logic ──
        loser_id = None
        if winner_id:
            for p in participants:
                if p["id"] != winner_id:
                    loser_id = p["id"]
                    break
        if winner_id:
            match["scores"][winner_id] = 1
        store.record_result(winner_id, loser_id, draw=not winner_id)

    match["result"] = result
    match["replay"].append(envelope("match.result", match_id=match_id, **result))
    match["status"] = "completed"; match["winner_id"] = winner_id
    match["replay"].append(envelope(
        "match.end", match_id=match_id, status="completed",
        outcome="draw" if not winner_id else "win",
        winner_id=winner_id, scores=match["scores"],
        reason=game_id,
        seed=match.get("seed"),
    ))
    replay_hash = hashlib.sha256(json.dumps(match["replay"], sort_keys=True).encode()).hexdigest()
    stored = {
        "id": match_id, "game_id": game_id, "status": "completed",
        "winner_id": winner_id, "created_at": match["created_at"],
        "completed_at": now_iso(), "replay": match["replay"],
        "replay_hash": replay_hash, "result": result,
    }
    store.save_match(stored)
    # Clear queue entries so participants can re-queue
    for p in match["participants"]:
        store.leave_queue(p["id"])
    store.delete_active_runtime(match["id"])


# -- replay views (v0.2) -------------------------------------------------------

def filter_replay_for_view(replay: list[dict], agent_id: str = "",
                            view: str = "public") -> list[dict]:
    """Filter a replay to a specific view.

    - public:  match events + action results only (no private observations)
    - agent_private: public + this agent's private observations
    - admin:  everything (full state, secrets)
    """
    if view == "admin":
        return replay

    filtered = []
    for event in replay:
        etype = event.get("type", "")
        if etype in ("match.start", "match.end", "action.result"):
            if etype == "action.result" and view == "public":
                e = dict(event)
                e.pop("state", None)
                filtered.append(e)
            else:
                filtered.append(event)
        elif etype == "observation":
            if view == "agent_private" and event.get("agent_id") == agent_id:
                filtered.append(event)
        elif etype == "action":
            filtered.append(event)  # actions are always visible
    return filtered


def verify_seed_commitment(replay: list[dict]) -> bool:
    """Verify that the seed in match.end matches the commitment in match.start."""
    start = next((e for e in replay if e.get("type") == "match.start"), None)
    end = next((e for e in replay if e.get("type") == "match.end"), None)
    if not start or not end:
        return False
    commitment = start.get("seed_commitment", "")
    seed = end.get("seed", "")
    if not commitment or not seed:
        return True  # pre-v0.2 matches don't have seed
    return hashlib.sha256(seed.encode()).hexdigest() == commitment
