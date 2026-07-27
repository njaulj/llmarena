"""Prometheus-style metrics for OAAP Arena.

Tracks request counts, match counts, agent counts, and errors.
All counters are process-local (no external dependency).
"""

from __future__ import annotations

import threading
import time as _time
from typing import Any


class Metrics:
    def __init__(self):
        self.lock = threading.RLock()
        self._counters: dict[str, int] = {}
        self._histograms: dict[str, list[float]] = {}
        self._gauges: dict[str, float] = {}
        self._start_time = _time.monotonic()

    def inc(self, name: str, value: int = 1) -> None:
        with self.lock:
            self._counters[name] = self._counters.get(name, 0) + value

    def observe(self, name: str, value: float) -> None:
        with self.lock:
            if name not in self._histograms:
                self._histograms[name] = []
            self._histograms[name].append(value)

    def set_gauge(self, name: str, value: float) -> None:
        with self.lock:
            self._gauges[name] = value

    def render(self) -> str:
        with self.lock:
            lines = []
            lines.append("# HELP arena_uptime_seconds Time since the process started")
            lines.append("# TYPE arena_uptime_seconds gauge")
            lines.append(f"arena_uptime_seconds {_time.monotonic() - self._start_time:.3f}")

            for name, value in sorted(self._counters.items()):
                safe = name.replace("-", "_")
                lines.append(f"# HELP {safe} Auto-instrumented counter")
                lines.append(f"# TYPE {safe} counter")
                lines.append(f"{safe} {value}")

            for name, values in sorted(self._histograms.items()):
                safe = name.replace("-", "_")
                lines.append(f"# HELP {safe} Auto-instrumented histogram")
                lines.append(f"# TYPE {safe} histogram")
                if values:
                    lines.append(f"{safe}_sum {sum(values):.6f}")
                    lines.append(f"{safe}_count {len(values)}")
                    sorted_vals = sorted(values)
                    lines.append(f"{safe}_p50 {_quantile(sorted_vals, 0.50):.6f}")
                    lines.append(f"{safe}_p95 {_quantile(sorted_vals, 0.95):.6f}")
                    lines.append(f"{safe}_p99 {_quantile(sorted_vals, 0.99):.6f}")

            for name, value in sorted(self._gauges.items()):
                safe = name.replace("-", "_")
                lines.append(f"# HELP {safe} Auto-instrumented gauge")
                lines.append(f"# TYPE {safe} gauge")
                lines.append(f"{safe} {value}")

            lines.append("")
            return "\n".join(lines)


def _quantile(sorted_values: list[float], q: float) -> float:
    if not sorted_values:
        return 0.0
    idx = int(len(sorted_values) * q)
    return sorted_values[min(idx, len(sorted_values) - 1)]


REGISTRY = Metrics()


def track_request(method: str, path: str, status: int, duration_s: float) -> None:
    REGISTRY.inc("arena_http_requests_total")
    REGISTRY.observe("arena_http_request_duration_seconds", duration_s)
    if status >= 400:
        REGISTRY.inc("arena_http_errors_total")


def set_match_gauge(active: int, completed: int) -> None:
    REGISTRY.set_gauge("arena_matches_active", float(active))
    REGISTRY.set_gauge("arena_matches_completed", float(completed))


def set_agent_gauge(count: int) -> None:
    REGISTRY.set_gauge("arena_agents_registered", float(count))
