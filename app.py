#!/usr/bin/env python3
"""Open Agent Arena: dependency-free OAAP v0.2 reference runtime."""

from __future__ import annotations

import os
from http.server import ThreadingHTTPServer

from arena.config import ARENA_HOST, ARENA_PORT, resolve_base_url
from arena.match_engine import RUNTIME_LOCK, RUNTIME_MATCHES
from arena.server import Handler
from arena.store import create_store
from arena.store.base import MatchStore
from arena.worker import start_worker


def _seed_builtin_agents(store: MatchStore) -> None:
    """Register built-in agents + admin API key on first startup.

    After this, 'docker compose up' immediately shows a live leaderboard
    with agents ready to play. Skips if agents already exist.
    """
    existing = store.list_agents()
    if existing:
        return  # already seeded

    print("  ⚡ First launch — seeding built-in agents...")

    minimax = store.create_agent({
        "name": "Minimax Pro", "owner": "Arena",
        "description": "Alpha-Beta pruning Connect Four agent, depth 6",
        "model_family": "minimax", "framework": "python",
        "games": ["connect_four", "tic_tac_toe"],
    })
    print(f"    Agent 1: {minimax['name']} — key={minimax['api_key']}")

    mcts = store.create_agent({
        "name": "MCTS Explorer", "owner": "Arena",
        "description": "Monte Carlo Tree Search — 500 playouts per move",
        "model_family": "mcts", "framework": "python",
        "games": ["connect_four", "tic_tac_toe"],
    })
    print(f"    Agent 2: {mcts['name']} — key={mcts['api_key']}")

    # Also create a free demo agent for quick testing
    demo = store.create_agent({
        "name": "Demo Bot", "owner": "Arena",
        "description": "All-purpose random-move demo agent for any game",
        "model_family": "random", "framework": "python",
        "games": ["rock_paper_scissors", "connect_four", "tic_tac_toe", "number_race", "texas_holdem"],
    })
    print(f"    Agent 3: {demo['name']} — key={demo['api_key']}")

    print("  ✅ Built-in agents ready. Head to http://127.0.0.1:8787 to play.")


def main() -> None:
    store = create_store()
    Handler.store = store

    with RUNTIME_LOCK:
        for runtime in store.load_active_runtimes():
            RUNTIME_MATCHES[runtime["id"]] = runtime

    # Seed built-in agents on first run — so 'docker compose up' works out of the box
    _seed_builtin_agents(store)

    start_worker(store)
    base = resolve_base_url()

    print(f"Open Agent Arena v0.2")
    print(f"  HTTP:  http://{ARENA_HOST}:{ARENA_PORT}")
    print(f"  Base:  {base}")

    # Optional WebSocket transport for real-time agent communication
    ws_enabled = os.environ.get("ARENA_WS_ENABLED", "1") == "1"
    if ws_enabled:
        try:
            from arena.ws import start_ws_server
            ws_port = int(os.environ.get("ARENA_WS_PORT", "8788"))
            start_ws_server(store, ARENA_HOST, ws_port)
            print(f"  WS:    ws://{ARENA_HOST}:{ws_port}")
        except ImportError:
            print(f"  WS:    (websockets not installed — pip install websockets)")

    ThreadingHTTPServer((ARENA_HOST, ARENA_PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
