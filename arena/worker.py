"""Background workers for OAAP Arena.

Runs a daemon thread alongside the HTTP server:

1. **Match timeout worker** — polls running matches and expires timed-out ones.
"""

from __future__ import annotations

import time as _time
import threading
from typing import Any

from arena.config import WORKER_TICK_INTERVAL_MS
from arena.match_engine import RUNTIME_LOCK, RUNTIME_MATCHES, _get_match_lock, expire_remote_match
from arena.store.base import MatchStore

WORKER_STARTED = False


def run_runtime_worker(store: MatchStore) -> None:
    """Main worker loop: poll running matches and expire timed-out ones."""
    global WORKER_STARTED
    WORKER_STARTED = True
    while True:
        # Snapshot matches under global lock (fast: just copy dict values)
        with RUNTIME_LOCK:
            matches = list(RUNTIME_MATCHES.values())
        # Expire each match under its own lock — other matches not blocked
        for runtime in matches:
            with _get_match_lock(runtime["id"]):
                expire_remote_match(store, runtime)
        _time.sleep(WORKER_TICK_INTERVAL_MS / 1000)


def start_worker(store: MatchStore) -> threading.Thread:
    """Start the match timeout worker daemon thread."""
    t = threading.Thread(
        target=run_runtime_worker, args=(store,),
        daemon=True, name="oaap-match-worker",
    )
    t.start()
    return t


def purge_expired_idempotency_periodically(store: MatchStore, interval_seconds: int = 3600) -> None:
    """Optional background cleanup of expired idempotency entries."""
    while True:
        _time.sleep(interval_seconds)
        try:
            count = store.purge_expired_idempotency()
            if count:
                pass  # could log cleanup count
        except Exception:
            pass
