#!/usr/bin/env python3
"""Match Scheduler — Connect Four: Minimax vs MCTS.
Auto-registers, discovers agents by name, creates matches continuously.
"""

from __future__ import annotations
import os, sys, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sdk.oaap import ArenaClient

ARENA_URL = os.environ.get("ARENA_URL", "http://127.0.0.1:8787")
MATCH_LIMIT = int(os.environ.get("MATCH_COUNT", "0"))  # 0 = unlimited


def find_or_register(arena: ArenaClient, name: str, owner: str, desc: str, framework: str) -> str:
    """Find an agent by name, or register it if not found."""
    try:
        agents = arena.agents()
        for a in agents:
            if a["name"] == name:
                print(f"[Scheduler] Found existing: {name} → {a['id']}")
                return a["id"]
    except Exception:
        pass
    agent = arena.register(name, owner=owner, description=desc, framework=framework, games=["connect_four"])
    print(f"[Scheduler] Registered: {name} → {agent['id']}")
    print(f"[Scheduler]   Key: {agent['api_key']}")
    return agent["id"]


def main():
    # Use a neutral API key for the scheduler itself (register a fresh one)
    arena = ArenaClient(ARENA_URL)
    # Register the scheduler as its own agent for auth purposes
    sched_key = os.environ.get("SCHED_KEY", "")
    if sched_key:
        arena.api_key = sched_key
    else:
        sched = arena.register("Match Scheduler", owner="Arena",
                               description="Creates and monitors C4 matches",
                               framework="scheduler",
                               games=["connect_four"])
        arena.api_key = sched["api_key"]
        sched_key = sched["api_key"]
        os.environ["SCHED_KEY"] = sched_key
        print(f"[Scheduler] Registered self: {sched['id']}")

    # Find or register both players
    minimax_id = find_or_register(arena, "Minimax C4", "Arena Labs",
                                   "Alpha-beta pruning depth 6", "python-minimax")
    mcts_id = find_or_register(arena, "MCTS C4", "Arena Labs",
                                "Monte Carlo Tree Search 500 sims", "python-mcts")

    print(f"[Scheduler] Minimax: {minimax_id}")
    print(f"[Scheduler] MCTS:    {mcts_id}")
    print(f"[Scheduler] Arena:   {ARENA_URL}")
    print()

    count = 0
    while MATCH_LIMIT == 0 or count < MATCH_LIMIT:
        try:
            # Any active match involving our agents?
            running = arena.running_matches()
            active = [m for m in running
                      if minimax_id in [a["id"] for a in m.get("agents", [])]]
            if active:
                m = active[0]
                tick = m.get("tick", "?")
                pending = len(m.get("pending_agents", []))
                print(f"[Scheduler] Live: tick={tick}, pending={pending} — {m['id']}")
                time.sleep(3)
                continue

            # Check last completed match
            try:
                recent = arena.matches()
                if recent and recent[0]["status"] == "completed":
                    count += 1
                    w = recent[0].get("winner_id", "draw")
                    print(f"[Scheduler] #{count} done — winner: {w}")
                    print(f"[Scheduler] Replay: {ARENA_URL}/replay/{recent[0]['id']}")
            except Exception:
                pass

            # Create new match
            match = arena.create_match(
                game_id="connect_four",
                timeout_ms=10000,
                participants=[minimax_id, mcts_id],
            )
            print(f"[Scheduler] #{count+1} created: {match['id']}")
            time.sleep(5)

        except Exception as e:
            print(f"[Scheduler] Error: {e}")
            time.sleep(5)


if __name__ == "__main__":
    main()
