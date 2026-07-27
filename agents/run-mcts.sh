#!/bin/bash
# MCTS C4 Agent — Monte Carlo Tree Search, 500 simulations/move
# Run independently. Pair with Minimax C4 for continuous play.
#
# Usage:
#   ./agents/run-mcts.sh
#   MCTS_KEY=oaap_xxx ./agents/run-mcts.sh

set -euo pipefail
ARENA_URL="${ARENA_URL:-http://127.0.0.1:8787}"
DIR="$(cd "$(dirname "$0")" && pwd)"

echo "MCTS C4 — Monte Carlo Tree Search 500 sims"
echo "Arena: $ARENA_URL"
echo ""

exec python3 "$DIR/mcts_c4.py"
