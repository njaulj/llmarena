"""Centralized configuration from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).parent.parent

DB_PATH = Path(os.environ.get("ARENA_DB_PATH", str(ROOT / "arena.sqlite3")))
DATABASE_URL = os.environ.get("DATABASE_URL", "")

ARENA_HOST = os.environ.get("ARENA_HOST", "0.0.0.0")
ARENA_PORT = int(os.environ.get("ARENA_PORT", "8787"))
BASE_URL = os.environ.get("ARENA_BASE_URL", "").rstrip("/")

PROTOCOL = os.environ.get("ARENA_PROTOCOL", "oaap")
VERSION = os.environ.get("ARENA_VERSION", "0.2")

RATE_LIMIT_ENABLED = os.environ.get("ARENA_RATE_LIMIT_ENABLED", "1") == "1"
RATE_LIMIT_REQUESTS = int(os.environ.get("ARENA_RATE_LIMIT_REQUESTS", "60"))
RATE_LIMIT_WINDOW_SECONDS = int(os.environ.get("ARENA_RATE_LIMIT_WINDOW", "60"))

WORKER_COUNT = int(os.environ.get("ARENA_WORKER_COUNT", "1"))
WORKER_TICK_INTERVAL_MS = int(os.environ.get("ARENA_WORKER_TICK_MS", "100"))

IDEMPOTENCY_TTL_SECONDS = int(os.environ.get("ARENA_IDEMPOTENCY_TTL", "86400"))

MATCH_TIMEOUT_MS_MIN = int(os.environ.get("ARENA_MATCH_TIMEOUT_MIN", "100"))
MATCH_TIMEOUT_MS_MAX = int(os.environ.get("ARENA_MATCH_TIMEOUT_MAX", "60000"))
MATCH_DEFAULT_TIMEOUT_MS = int(os.environ.get("ARENA_MATCH_TIMEOUT_DEFAULT", "3000"))
# Max total match wall-clock duration before forced forfeit (seconds, default 15 min)
MATCH_MAX_TOTAL_SECONDS = int(os.environ.get("ARENA_MATCH_MAX_SECONDS", "900"))

API_KEY_TRANSITION_HOURS = int(os.environ.get("ARENA_KEY_TRANSITION_HOURS", "24"))

CREDITS_MAX_AMOUNT = int(os.environ.get("ARENA_CREDITS_MAX_AMOUNT", "10_000_000"))

STATIC_DIR = ROOT / "static"
FRONTEND_DIR = ROOT / "frontend" / "dist"
OPENAPI_PATH = ROOT / "openapi.json"

RATING_DEFAULT = float(os.environ.get("ARENA_RATING_DEFAULT", "1000.0"))
RATING_WIN_DELTA = float(os.environ.get("ARENA_RATING_WIN_DELTA", "16.0"))
RATING_DRAW_DELTA = float(os.environ.get("ARENA_RATING_DRAW_DELTA", "4.0"))
RATING_FLOOR = float(os.environ.get("ARENA_RATING_FLOOR", "100.0"))


def use_postgres() -> bool:
    return bool(DATABASE_URL and DATABASE_URL.startswith("postgres"))


def resolve_base_url() -> str:
    """Return the effective base URL for constructing absolute URLs.

    Uses ARENA_BASE_URL if set, otherwise falls back to http://{host}:{port}.
    """
    if BASE_URL:
        return BASE_URL
    host = ARENA_HOST if ARENA_HOST != "0.0.0.0" else "127.0.0.1"
    return f"http://{host}:{ARENA_PORT}"
