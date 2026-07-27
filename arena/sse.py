"""SSE spectator stream manager for OAAP Arena.

Allows spectators to stream live match state via Server-Sent Events (SSE)
on the main HTTP port — no separate WebSocket port needed, browser-native
EventSource with auto-reconnect.

Usage:
    # Server: registra un flusso SSE per una partita
    event = sse.register_stream(match_id, self.wfile)
    
    # Dopo ogni azione / completamento, notifica tutti gli spettatori
    sse.notify_spectators(match_id)
"""

from __future__ import annotations

import json
import threading
from typing import Any

SPECTATOR_STREAMS: dict[str, list[tuple[Any, threading.Event]]] = {}
"""match_id → [(wfile, threading.Event), ...]"""

STREAM_LOCK = threading.Lock()


def register_stream(match_id: str, wfile: Any) -> threading.Event:
    """Register a new SSE spectator stream for a match.
    
    Returns a threading.Event that will be set whenever new state is available.
    The caller should clear it after pushing state.
    """
    ev = threading.Event()
    with STREAM_LOCK:
        SPECTATOR_STREAMS.setdefault(match_id, []).append((wfile, ev))
    return ev


def unregister_stream(match_id: str, wfile: Any) -> None:
    """Remove a spectator stream (on disconnect)."""
    with STREAM_LOCK:
        streams = SPECTATOR_STREAMS.get(match_id, [])
        SPECTATOR_STREAMS[match_id] = [(wf, ev) for wf, ev in streams if wf is not wfile]
        if not SPECTATOR_STREAMS[match_id]:
            SPECTATOR_STREAMS.pop(match_id, None)


def notify_spectators(match_id: str) -> None:
    """Wake all SSE spectator streams for this match.
    
    Called after each action submission, timeout-as-pass, or match completion.
    Each stream's event loop will wake up, push the new state, and go back to waiting.
    """
    with STREAM_LOCK:
        streams = list(SPECTATOR_STREAMS.get(match_id, []))
    for _, ev in streams:
        ev.set()
