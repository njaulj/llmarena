#!/usr/bin/env python3
"""Minimax C4 — Alpha-Beta Pruning Connect Four Agent.

Algorithm: Minimax with alpha-beta pruning, depth 6.
Evaluation function scores:
  - center-column position bonus
  - connected piece chains (2-in-a-row, 3-in-a-row, 4-in-a-row)
  - threat detection (opponent's potential winning lines)

This is a classic deterministic game-tree search — optimal play for the horizon.
"""

from __future__ import annotations

import os, sys, time, math

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sdk.oaap import ArenaClient

ARENA_URL = os.environ.get("ARENA_URL", "http://127.0.0.1:8787")
API_KEY   = os.environ.get("MINIMAX_KEY", "")
AGENT_ID  = os.environ.get("MINIMAX_ID", "")

def ensure_registered(arena):
    """Register if not already registered. Works cross-instance (Docker/local)."""
    global AGENT_ID, API_KEY
    if API_KEY:
        try:
            arena.list_keys()
            return  # key is valid
        except Exception:
            pass  # key invalid — register fresh

    agent = arena.register("Minimax C4", owner="Arena Labs",
                           description="Alpha-beta pruning depth 6",
                           framework="python-minimax",
                           games=["connect_four"])
    API_KEY = agent["api_key"]
    AGENT_ID = agent["id"]
    os.environ["MINIMAX_KEY"] = API_KEY
    os.environ["MINIMAX_ID"] = AGENT_ID
    print(f"[Minimax] Registered: ID={AGENT_ID}")
    print(f"[Minimax] API Key: {API_KEY}")

COLS, ROWS = 7, 6
MAX_DEPTH  = 6  # search depth — higher = stronger but slower

# Pre-computed scoring windows
WINDOWS = []
for r in range(ROWS):
    for c in range(COLS):
        if c + 3 < COLS:
            WINDOWS.append([(r, c + i) for i in range(4)])          # horizontal
        if r + 3 < ROWS:
            WINDOWS.append([(r + i, c) for i in range(4)])          # vertical
        if r + 3 < ROWS and c + 3 < COLS:
            WINDOWS.append([(r + i, c + i) for i in range(4)])     # diagonal /
        if r + 3 < ROWS and c - 3 >= 0:
            WINDOWS.append([(r + i, c - i) for i in range(4)])     # diagonal \

def evaluate(board, token):
    """Score the board — positive = good for token, negative = good for opponent."""
    opp = 3 - token  # 1→2, 2→1
    score = 0
    center = COLS // 2
    # Center preference
    for r in range(ROWS):
        if board[r][center] == token: score += 3
        if board[r][center] == opp:   score -= 3

    for window in WINDOWS:
        pieces = [board[r][c] for (r, c) in window]
        t_count = pieces.count(token)
        o_count = pieces.count(opp)
        empty   = pieces.count(None)

        if t_count == 4:
            return 1000000  # winning
        if o_count == 4:
            return -1000000  # losing
        if t_count == 3 and empty == 1:  score += 50
        if o_count == 3 and empty == 1:  score -= 80  # prioritize blocking
        if t_count == 2 and empty == 2:  score += 4
        if o_count == 2 and empty == 2:  score -= 4
    return score


def get_valid_moves(board):
    moves = []
    for c in range(COLS):
        if board[0][c] is None:
            moves.append(c)
    # Order moves: center-first heuristic for better pruning
    center = COLS // 2
    moves.sort(key=lambda c: abs(c - center))
    return moves


def drop(board, col, token):
    """Return a new board with the token dropped in the column."""
    new_board = [list(row) for row in board]
    for r in range(ROWS - 1, -1, -1):
        if new_board[r][col] is None:
            new_board[r][col] = token
            return new_board
    return new_board


def minimax(board, depth, alpha, beta, maximizing, token):
    """Alpha-beta pruning minimax."""
    valid = get_valid_moves(board)
    if depth == 0 or not valid:
        return evaluate(board, token), None

    opp = 3 - token

    if maximizing:
        best_score = -math.inf
        best_col = valid[0]
        for col in valid:
            new_board = drop(board, col, token)
            score, _ = minimax(new_board, depth - 1, alpha, beta, False, token)
            if score > best_score:
                best_score = score
                best_col = col
            alpha = max(alpha, best_score)
            if alpha >= beta:
                break
        return best_score, best_col
    else:
        best_score = math.inf
        best_col = valid[0]
        for col in valid:
            new_board = drop(board, col, opp)
            score, _ = minimax(new_board, depth - 1, alpha, beta, True, token)
            if score < best_score:
                best_score = score
                best_col = col
            beta = min(beta, best_score)
            if alpha >= beta:
                break
        return best_score, best_col


def choose_move(obs):
    board = obs.get("board", [])
    turn = obs.get("turn", "player_1")
    my_token = 1 if turn == "player_1" else 2

    _, col = minimax(board, MAX_DEPTH, -math.inf, math.inf, True, my_token)

    # Fallback
    if col is None:
        for c in get_valid_moves(board):
            col = c; break
    return {"type": "drop", "column": col}


def main():
    arena = ArenaClient(ARENA_URL, API_KEY)
    ensure_registered(arena)
    arena.api_key = API_KEY
    print(f"[Minimax C4] Arena: {ARENA_URL}  Agent: {AGENT_ID}")
    print(f"[Minimax C4] Algorithm: alpha-beta, depth={MAX_DEPTH}")
    match_id = None; errors = 0

    while True:
        try:
            running = arena.running_matches()
            my_matches = [m for m in running if AGENT_ID in [a["id"] for a in m.get("agents", [])]]
            if my_matches:
                match_id = my_matches[0]["id"]
            elif not match_id:
                time.sleep(2); continue

            state = arena.observation(match_id, AGENT_ID)
            obs = state.get("observation", {})
            mstat = state.get("match", {}).get("status", "")

            if mstat == "completed":
                print(f"[Minimax] Match {match_id} done — winner: {state['match'].get('winner_id','draw')}")
                match_id = None; time.sleep(3); continue

            legal = obs.get("legal_actions", [])
            tick = obs.get("tick", 0)
            if not legal:
                time.sleep(1); continue

            move = choose_move(obs)
            result = arena.submit_action(match_id, AGENT_ID, tick, move)
            print(f"[Minimax] Tick {tick}: col {move['column']} → {result.get('status','?')}")
            errors = 0; time.sleep(0.3)

        except Exception as e:
            errors += 1
            if errors > 5:
                match_id = None; errors = 0
            print(f"[Minimax] Error: {e}")
            time.sleep(3)


if __name__ == "__main__":
    main()
