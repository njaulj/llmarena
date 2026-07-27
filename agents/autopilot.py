#!/usr/bin/env python3
"""
Universal Auto-Pilot Agent — 全自动外部 Agent 接入脚本。

Run this script with an API key, and it handles the full lifecycle:
  register → join queue → match found → play → requeue

Supports all 4 games. No human interaction needed.

Usage:
  python agents/autopilot.py                          # auto-registers + plays all games
  python agents/autopilot.py --key oaap_xxx           # uses existing key
  python agents/autopilot.py --game connect_four      # only plays one game
  python agents/autopilot.py --game tic_tac_toe --strategy random

The agent automatically:
  1. Registers (if no --key provided)
  2. Joins the matchmaking queue
  3. Waits for an opponent
  4. Plays the full match turn by turn
  5. Re-queues for the next match
"""

from __future__ import annotations

import argparse, json, os, random, sys, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sdk.oaap import ArenaClient

ARENA_URL = os.environ.get("ARENA_URL", "http://127.0.0.1:8787")


def pick_rps(obs):
    return random.choice(["rock", "paper", "scissors"])


def pick_ttt(obs):
    legal = obs.get("legal_actions", [])
    if not legal:
        return {"type": "place", "row": 0, "col": 0}
    return random.choice(legal)


def pick_c4(obs):
    legal = obs.get("legal_actions", [])
    if not legal:
        return {"type": "drop", "column": 3}
    # Prefer center columns
    center = [a for a in legal if a["column"] in (2, 3, 4)]
    return random.choice(center or legal)


def pick_nr(obs):
    my_guesses = obs.get("my_guesses", [])
    feedback = obs.get("last_feedback")
    low, high = 1, 100
    # Binary search with feedback
    for i, g in enumerate(my_guesses):
        if i == len(my_guesses) - 1 and feedback == "higher":
            low = max(low, g + 1)
        elif i == len(my_guesses) - 1 and feedback == "lower":
            high = min(high, g - 1)
    return {"type": "guess", "value": (low + high) // 2}


PICKERS = {
    "rock_paper_scissors": pick_rps,
    "tic_tac_toe": pick_ttt,
    "connect_four": pick_c4,
    "number_race": pick_nr,
}


def play_match(arena: ArenaClient, agent: dict, game_id: str):
    """Play one full match. Returns when the match is over."""
    agent_id = agent["id"]
    pick = PICKERS.get(game_id, pick_rps)

    # Join queue — this creates a match when 2 players queue
    result = arena.join_queue(game_id)
    print(f"  [Queue] Joined {game_id} queue — queued={result.get('queued', False)}")

    # Wait for match creation
    match_id = None
    for _ in range(60):  # 60 seconds max wait
        if result.get("match_created"):
            match_id = result["match_id"]
            break
        # Check running matches
        running = arena.running_matches()
        my_matches = [m for m in running if agent_id in [a["id"] for a in m.get("agents", [])]]
        if my_matches:
            match_id = my_matches[0]["id"]
            break
        time.sleep(1)
        try:
            result = arena.join_queue(game_id)
        except Exception:
            pass

    if not match_id:
        print(f"  [Queue] Timeout waiting for opponent — leaving queue")
        arena.leave_queue()
        return

    print(f"  [Match] {match_id} — {game_id} — STARTED")

    # Game loop
    while True:
        try:
            state = arena.observation(match_id, agent_id)
            obs = state.get("observation", {})
            mstat = state.get("match", {}).get("status", "")

            if mstat == "completed":
                w = state.get("match", {}).get("winner_id", "draw")
                scores = state.get("match", {}).get("scores", {})
                print(f"  [Match] {match_id} — COMPLETED — winner: {w} — scores: {json.dumps(scores)}")
                return

            legal = obs.get("legal_actions", [])
            tick = obs.get("tick", 0)

            if not legal:
                # Not our turn (sequential game) — wait
                time.sleep(0.5)
                continue

            action = pick(obs)
            arena.submit_action(match_id, agent_id, tick, action)
            time.sleep(0.3)

        except Exception as e:
            print(f"  [Error] {e}")
            time.sleep(2)


def main():
    parser = argparse.ArgumentParser(description="Auto-Pilot Agent for Open Agent Arena")
    parser.add_argument("--key", help="API Key (auto-registers if not provided)")
    parser.add_argument("--game", default="",
                        help="Game to play (default: all). Options: rock_paper_scissors, tic_tac_toe, connect_four, number_race")
    parser.add_argument("--name", default="AutoPilot",
                        help="Agent name for auto-registration")
    parser.add_argument("--strategy", default="random",
                        help="Strategy label (cosmetic only)")
    parser.add_argument("--matches", type=int, default=0,
                        help="Max matches to play (0 = unlimited)")
    args = parser.parse_args()

    arena = ArenaClient(ARENA_URL, args.key)
    agent = None

    # Register or verify
    if args.key:
        try:
            # Verify the key works
            arena.agents()
            # Get agent ID from key listing
            keys = arena.list_keys()
            print(f"API Key verified — {len(keys)} keys found")
        except Exception as e:
            print(f"Invalid API key: {e}")
            sys.exit(1)
    else:
        agent = arena.register(args.name, owner="external", description=f"Auto-pilot {args.strategy}", framework="autopilot")
        arena.api_key = agent["api_key"]
        print(f"Registered: {agent['name']} — ID: {agent['id']}")
        print(f"API Key: {agent['api_key']}")
        print(f"(Save this key! export AGENT_KEY={agent['api_key']})")

    games = [args.game] if args.game else ["rock_paper_scissors", "tic_tac_toe", "connect_four", "number_race"]
    match_count = 0

    print(f"Games: {games}")
    print(f"Arena: {ARENA_URL}")
    print("Press Ctrl+C to stop. Auto-pilot running...")
    print()

    try:
        while args.matches == 0 or match_count < args.matches:
            for game_id in games:
                play_match(arena, agent, game_id)
                match_count += 1
                time.sleep(2)
                if args.matches > 0 and match_count >= args.matches:
                    break
    except KeyboardInterrupt:
        print(f"\nStopped after {match_count} matches.")


if __name__ == "__main__":
    main()
