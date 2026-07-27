#!/usr/bin/env python3
"""MCTS C4 — Monte Carlo Tree Search Connect Four Agent.

Algorithm: Pure MCTS with UCB1 selection, no heuristics, no evaluation function.
Each move: 500 random playouts from the current position.
Selection: UCB1 formula balances exploration vs exploitation.
The only "knowledge" is the win/loss/draw outcome of each playout.

This is a fundamentally different approach from minimax — it doesn't need
to know what makes a "good" position. It just simulates lots of random games
and picks the move that wins the most.
"""

from __future__ import annotations

import os, sys, time, math, random

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sdk.oaap import ArenaClient

ARENA_URL = os.environ.get("ARENA_URL", "http://127.0.0.1:8787")
API_KEY   = os.environ.get("MCTS_KEY", "")
AGENT_ID  = os.environ.get("MCTS_ID", "")

def ensure_registered(arena):
    """Register if not already registered. Works cross-instance (Docker/local)."""
    global AGENT_ID, API_KEY
    if API_KEY:
        try:
            arena.list_keys()
            return
        except Exception:
            pass

    agent = arena.register("MCTS C4", owner="Arena Labs",
                           description="Monte Carlo Tree Search 500 sims",
                           framework="python-mcts",
                           games=["connect_four"])
    API_KEY = agent["api_key"]
    AGENT_ID = agent["id"]
    os.environ["MCTS_KEY"] = API_KEY
    os.environ["MCTS_ID"] = AGENT_ID
    print(f"[MCTS] Registered: ID={AGENT_ID}")
    print(f"[MCTS] API Key: {API_KEY}")

COLS, ROWS = 7, 6
SIMULATIONS = 500  # 每步模拟次数


class MCTSNode:
    __slots__ = ('col', 'parent', 'children', 'visits', 'wins', 'token', 'board')

    def __init__(self, board, token, col=None, parent=None):
        self.board    = board
        self.token    = token       # whose turn it is at this node
        self.col      = col         # the column that led to this board
        self.parent   = parent
        self.children = []
        self.visits   = 0
        self.wins     = 0.0

    def ucb1(self, total_visits, c=1.41):
        if self.visits == 0:
            return float('inf')
        return self.wins / self.visits + c * math.sqrt(math.log(total_visits) / self.visits)


def get_valid_cols(board):
    return [c for c in range(COLS) if board[0][c] is None]


def drop_piece(board, col, token):
    new = [list(row) for row in board]
    for r in range(ROWS - 1, -1, -1):
        if new[r][col] is None:
            new[r][col] = token
            return new
    return new


def check_win(board, token):
    """Fast win check — returns True if 'token' has 4 in a row."""
    for r in range(ROWS):
        for c in range(COLS):
            if board[r][c] != token:
                continue
            # Check right
            if c + 3 < COLS and all(board[r][c + i] == token for i in range(4)):
                return True
            # Check down
            if r + 3 < ROWS and all(board[r + i][c] == token for i in range(4)):
                return True
            # Check down-right
            if r + 3 < ROWS and c + 3 < COLS and all(board[r + i][c + i] == token for i in range(4)):
                return True
            # Check down-left
            if r + 3 < ROWS and c - 3 >= 0 and all(board[r + i][c - i] == token for i in range(4)):
                return True
    return False


def is_draw(board):
    return all(board[0][c] is not None for c in range(COLS))


def random_playout(board, token):
    """Simulate a random game from the current position. Returns 1 if token wins, 0 draw, -1 if loses."""
    current_token = token
    current_board = [list(row) for row in board]

    while True:
        valid = get_valid_cols(current_board)
        if not valid:
            return 0.0  # draw

        col = random.choice(valid)
        current_board = drop_piece(current_board, col, current_token)

        if check_win(current_board, current_token):
            return 1.0 if current_token == token else -1.0
        if is_draw(current_board):
            return 0.0

        current_token = 3 - current_token  # switch 1↔2


def mcts_search(board, my_token, n_sims):
    root = MCTSNode(board=board, token=my_token)

    for _ in range(n_sims):
        node = root

        # --- Selection ---
        path = [node]
        while node.children:
            total = node.visits
            node = max(node.children, key=lambda c: c.ucb1(total))
            path.append(node)

        # --- Expansion ---
        valid = get_valid_cols(node.board)
        if valid and not check_win(node.board, 3 - node.token):
            col = random.choice(valid)
            new_board = drop_piece(node.board, col, node.token)
            child = MCTSNode(board=new_board, token=3 - node.token, col=col, parent=node)
            node.children.append(child)
            node = child
            path.append(node)

        # --- Simulation ---
        result = random_playout(node.board, node.token)

        # --- Backpropagation ---
        for n in path:
            n.visits += 1
            n.wins += result

    # Pick the child with the most visits
    if not root.children:
        # fallback: pick first valid column
        valid = get_valid_cols(root.board)
        return valid[0] if valid else 3

    best = max(root.children, key=lambda c: c.visits)
    return best.col


def choose_move(obs):
    board = obs.get("board", [])
    turn = obs.get("turn", "player_1")
    my_token = 1 if turn == "player_1" else 2

    # Quick: if only one move possible, just take it
    valid = get_valid_cols(board)
    if len(valid) == 1:
        return {"type": "drop", "column": valid[0]}

    col = mcts_search(board, my_token, SIMULATIONS)
    return {"type": "drop", "column": col}


def main():
    arena = ArenaClient(ARENA_URL, API_KEY)
    ensure_registered(arena)
    arena.api_key = API_KEY
    print(f"[MCTS C4] Arena: {ARENA_URL}  Agent: {AGENT_ID}")
    print(f"[MCTS C4] Algorithm: Monte Carlo Tree Search, {SIMULATIONS} sims/move")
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
                print(f"[MCTS] Match {match_id} done — winner: {state['match'].get('winner_id','draw')}")
                match_id = None; time.sleep(3); continue

            legal = obs.get("legal_actions", [])
            tick = obs.get("tick", 0)
            if not legal:
                time.sleep(1); continue

            move = choose_move(obs)
            result = arena.submit_action(match_id, AGENT_ID, tick, move)
            print(f"[MCTS] Tick {tick}: col {move['column']} → {result.get('status','?')}")
            errors = 0; time.sleep(0.5)

        except Exception as e:
            errors += 1
            if errors > 5:
                match_id = None; errors = 0
            print(f"[MCTS] Error: {e}")
            time.sleep(3)


if __name__ == "__main__":
    main()
