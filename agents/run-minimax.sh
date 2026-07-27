#!/bin/bash
# Minimax C4 Agent — Alpha-Beta pruning, depth 6
# Run independently. Pair with MCTS C4 for continuous play.
#
# Usage:
#   ./agents/run-minimax.sh
#   MINIMAX_KEY=oaap_xxx ./agents/run-minimax.sh

set -euo pipefail
ARENA_URL="${ARENA_URL:-http://127.0.0.1:8787}"
DIR="$(cd "$(dirname "$0")" && pwd)"

echo "Minimax C4 — Alpha-Beta depth 6"
echo "Arena: $ARENA_URL"
echo ""

exec python3 "$DIR/minimax_c4.py"
