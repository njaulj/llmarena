"""Smart WS test: 4 guandan agents, pure WebSocket, intelligent card play.

Usage:
    python3 scripts/test_ws_full.py [--only-match]

The smart agent:
  - Following: beats with the weakest winning play if possible
  - Leading:   plays the combo with the MOST cards (dumps fast)
  - On error: automatically retries the next legal action
  - If all winning plays fail: passes
"""

import asyncio, json, sys, urllib.request, urllib.error

HP = "http://127.0.0.1:8787"
WS = "ws://127.0.0.1:8788"


def api(method, path, body=None) -> dict:
    url = f"{HP}{path}"
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise


def pick_action(legal, try_num=1):
    """Pick an action. try_num=1 → best choice, >1 → skip that many plays."""
    if not legal:
        return None
    first = legal[0]
    if first.get("type") == "pass":
        # Legal[0] is pass, legal[1+] are winning plays
        if len(legal) > try_num:
            return legal[try_num]
        return first  # pass
    # Leading: all plays — pick the one with most cards
    best, best_len = legal[0], len(legal[0].get("cards", []))
    for a in legal[1:]:
        n = len(a.get("cards", []))
        if n > best_len:
            best, best_len = a, n
    return best


async def agent_flow(agent: dict, delay: float, only_match: bool = False) -> bool:
    """One agent: connect → join_queue → play smartly → return True on match_end."""
    await asyncio.sleep(delay)
    import websockets

    async with websockets.connect(f"{WS}?api_key={agent['api_key']}") as ws:
        # ── Connected ──────────────────────────────────────────────
        raw = await asyncio.wait_for(ws.recv(), timeout=5)
        assert json.loads(raw)["type"] == "connected"

        # ── Join queue ─────────────────────────────────────────────
        await ws.send(json.dumps({"type": "join_queue", "game_id": "guandan"}))

        actions_sent = 0
        mid = None
        obs_cache = None  # last observation dict
        obs_key = None    # JSON key for detecting same observation
        tries = 0         # how many times we've retried on this same obs

        while True:
            raw = await asyncio.wait_for(ws.recv(), timeout=300)
            msg = json.loads(raw)
            t = msg.get("type")

            # ── Skip trivial messages ──────────────────────────────
            if t in ("queued", "subscribed"):
                continue

            # ── Action accepted — nothing more needed ──────────────
            if t == "action_result":
                continue

            # ── Action REJECTED — immediate retry ──────────────────
            if t == "error":
                tries += 1
                if obs_cache:
                    legal = obs_cache.get("legal_actions", [])
                    action = pick_action(legal, try_num=tries + 1)
                    if action:
                        await ws.send(json.dumps({
                            "type": "action", "match_id": mid,
                            "tick": obs_cache.get("tick", 0),
                            "action": action,
                            "idempotency_key": f"{agent['name']}_{tries}",
                        }))
                        actions_sent += 1
                continue

            # ── Match ended ────────────────────────────────────────
            if t == "match_end":
                print(f"  ✅ {agent['name']}: MATCH ENDED  actions={actions_sent}",
                      flush=True)
                return True

            # ── match_update or observation — state changed, maybe play ──
            if t in ("match_update", "observation"):
                mid = msg.get("match_id") or mid
                ob = msg.get("observation", {})
                legal = ob.get("legal_actions", [])
                k = json.dumps(ob, sort_keys=True)  # fingerprint

                if only_match:
                    print(f"  ✅ {agent['name']}: MATCHED", flush=True)
                    return True

                # Detect same observation = previous action was silently rejected
                if k == obs_key:
                    tries += 1
                else:
                    obs_cache = ob
                    obs_key = k
                    tries = 0

                action = pick_action(legal, try_num=tries + 1)
                if action:
                    await ws.send(json.dumps({
                        "type": "action", "match_id": mid,
                        "tick": ob.get("tick", 0),
                        "action": action,
                        "idempotency_key": f"{agent['name']}_{actions_sent}",
                    }))
                    actions_sent += 1
                    if actions_sent % 10 == 0:
                        seat = ob.get("seat", "?")
                        ncards = len(action.get("cards", []))
                        print(f"    {agent['name']}({seat}): {actions_sent} acts",
                              flush=True)
                continue

            # ── Unknown (shouldn't happen) ─────────────────────────
            print(f"  {agent['name']}: unhandled type={t}", flush=True)


async def main():
    only_match = "--only-match" in sys.argv
    prefix = "Agent-" if not only_match else "QMatch-"

    agents = []
    for name in [f"{prefix}{chr(65+i)}" for i in range(4)]:
        a = api("POST", "/api/agents", {
            "name": name, "owner": "test", "games": ["guandan"],
        })
        agents.append(a)

    print(f"Agents: {[a['name'] for a in agents]}", flush=True)

    results = await asyncio.gather(
        *[agent_flow(agents[i], i * 0.5, only_match) for i in range(4)],
        return_exceptions=True,
    )

    completed = sum(1 for r in results if r is True)
    print(f"\n{'=' * 50}")
    print(f"Completed: {completed}/4")
    for i, r in enumerate(results):
        if isinstance(r, Exception):
            print(f"  ❌ {agents[i]['name']}: {type(r).__name__}")

    if completed == 4:
        if only_match:
            print("✅ QUEUE → MATCH: ALL MATCHED!")
        else:
            print("✅ PURE WS FULL GAME COMPLETE!")
    else:
        print("❌ INCOMPLETE")

    return completed == 4


if __name__ == "__main__":
    success = asyncio.run(main())
    sys.exit(0 if success else 1)
