#!/bin/bash
# Match Scheduler — creates Connect Four matches between Minimax and MCTS
# Run this alongside both agents. The scheduler creates and monitors matches.
#
# Usage:
#   ./agents/run-scheduler.sh

set -euo pipefail
ARENA_URL="${ARENA_URL:-http://127.0.0.1:8787}"
DIR="$(cd "$(dirname "$0")" && pwd)"

echo "Match Scheduler — Minimax C4 vs MCTS C4"
echo "Arena: $ARENA_URL"
echo ""

exec python3 "$DIR/match_scheduler.py"
