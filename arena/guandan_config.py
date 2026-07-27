"""
掼蛋 (Guandan) game-specific configuration.

All timing and gameplay parameters are centralized here for easy tuning.
Modify these values to adjust game behavior without touching engine logic.
"""

import os

# ── Turn time limits (milliseconds) ─────────────────────────────────────
# First turn after deal: 30s (players need to plan their strategy)
# Subsequent turns: 20s (quicker follow-up plays)

TURNTIME_FIRST_MS = int(os.environ.get("GUANDAN_TURNTIME_FIRST_MS", "30000"))
TURNTIME_DEFAULT_MS = int(os.environ.get("GUANDAN_TURNTIME_DEFAULT_MS", "20000"))

# ── Timeout behavior ────────────────────────────────────────────────────
# When True, timeout is treated as auto-pass (game continues).
# When False, timeout forfeits the match (original behavior).
TIMEOUT_AS_PASS = os.environ.get("GUANDAN_TIMEOUT_AS_PASS", "1") == "1"
