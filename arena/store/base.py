"""Abstract base for match storage backends."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from abc import ABC, abstractmethod
from typing import Any

from arena.models import Agent, ApiKey, AuditEvent, Match, Organization, new_id, now_iso


class MatchStore(ABC):
    """Abstract storage interface for OAAP Arena.

    Implementations: SqliteStore, PostgresStore.
    """

    # -- agents ------------------------------------------------------------

    @abstractmethod
    def list_agents(self) -> list[dict[str, Any]]:
        ...

    @abstractmethod
    def get_agent(self, agent_id: str) -> dict[str, Any] | None:
        ...

    @abstractmethod
    def create_agent(self, data: dict[str, Any]) -> dict[str, Any]:
        ...

    # -- api keys ----------------------------------------------------------

    @abstractmethod
    def verify_api_key(self, api_key: str) -> dict[str, Any] | None:
        """Return {agent_id, scopes} or None."""

    @abstractmethod
    def rotate_api_key(self, agent_id: str) -> str:
        """Issue a new key; returns the new plaintext key."""

    @abstractmethod
    def revoke_api_key(self, agent_id: str, key_hash: str | None = None) -> None:
        """Revoke a key (or all keys for the agent if key_hash is None)."""

    @abstractmethod
    def list_api_keys(self, agent_id: str) -> list[dict[str, Any]]:
        ...

    @staticmethod
    def hash_key(api_key: str) -> str:
        return hashlib.sha256(api_key.encode()).hexdigest()

    @staticmethod
    def generate_api_key() -> str:
        return "oaap_" + secrets.token_urlsafe(24)

    @staticmethod
    def constant_time_compare(a: str, b: str) -> bool:
        return hmac.compare_digest(a, b)

    # -- rate limiting -----------------------------------------------------

    @abstractmethod
    def check_rate_limit(self, agent_id: str, window_seconds: int, max_requests: int) -> bool:
        """Return True if the request is allowed."""

    # -- organizations -----------------------------------------------------

    @abstractmethod
    def create_organization(self, name: str, agent_id: str) -> dict[str, Any]:
        ...

    @abstractmethod
    def is_org_member(self, org_id: str, agent_id: str) -> bool:
        ...

    @abstractmethod
    def org_summary(self, org_id: str) -> dict[str, Any] | None:
        ...

    @abstractmethod
    def org_member_role(self, org_id: str, agent_id: str) -> str | None:
        ...

    @abstractmethod
    def add_org_member(self, org_id: str, agent_id: str, role: str) -> None:
        ...

    @abstractmethod
    def remove_org_member(self, org_id: str, agent_id: str) -> None:
        ...

    # -- credits -----------------------------------------------------------

    @abstractmethod
    def grant_credits(self, org_id: str, amount: int, kind: str, reference: str) -> dict[str, Any]:
        ...

    @abstractmethod
    def create_prize(self, org_id: str, match_id: str, amount: int, currency: str) -> dict[str, Any]:
        ...

    # -- matches -----------------------------------------------------------

    @abstractmethod
    def save_match(self, match: dict[str, Any]) -> None:
        ...

    @abstractmethod
    def list_matches(self) -> list[dict[str, Any]]:
        ...

    @abstractmethod
    def get_match(self, match_id: str) -> dict[str, Any] | None:
        ...

    @abstractmethod
    def record_result(self, winner_id: str | None, loser_id: str | None, draw: bool = False) -> None:
        ...

    # -- active runtime snapshots ------------------------------------------

    @abstractmethod
    def save_active_runtime(self, match: dict[str, Any]) -> None:
        ...

    @abstractmethod
    def delete_active_runtime(self, match_id: str) -> None:
        ...

    @abstractmethod
    def load_active_runtimes(self) -> list[dict[str, Any]]:
        ...

    # -- idempotency -------------------------------------------------------

    @abstractmethod
    def check_idempotent(self, idempotency_key: str) -> dict[str, Any] | None:
        """Return cached result if the key was already processed."""

    @abstractmethod
    def save_idempotent(self, idempotency_key: str, result: dict[str, Any]) -> None:
        ...

    @abstractmethod
    def purge_expired_idempotency(self, ttl_seconds: int) -> int:
        """Delete expired entries; returns count removed."""

    # -- audit -------------------------------------------------------------

    @abstractmethod
    def write_audit_event(self, event: AuditEvent) -> None:
        ...

    @abstractmethod
    def query_audit_events(self, resource_type: str = "", resource_id: str = "", limit: int = 50) -> list[dict[str, Any]]:
        ...

    # -- replay integrity --------------------------------------------------

    @abstractmethod
    def set_replay_hash(self, match_id: str, replay_hash: str) -> None:
        ...

    # -- health ------------------------------------------------------------

    @abstractmethod
    def health_check(self) -> bool:
        """Return True if the database is reachable."""

    # -- matchmaking queue ------------------------------------------------

    @abstractmethod
    def join_queue(self, agent_id: str, game_id: str, need: int = 2) -> dict[str, Any]:
        """Join the matchmaking queue. Returns the queue entry.
        If enough players are waiting (need), creates a match and returns match info."""
        ...

    @abstractmethod
    def leave_queue(self, agent_id: str) -> None:
        """Leave the matchmaking queue."""

    @abstractmethod
    def list_queue(self, game_id: str = "") -> list[dict[str, Any]]:
        """List agents currently queued for a game (or all games)."""

    @abstractmethod
    def open_match(self, agent_id: str, game_id: str, timeout_ms: int) -> str:
        """Create an open match waiting for an opponent. Returns match_id."""

    @abstractmethod
    def list_open_matches(self, game_id: str = "") -> list[dict[str, Any]]:
        """List matches waiting for a second player."""

    @abstractmethod
    def join_open_match(self, match_id: str, agent_id: str) -> dict[str, Any] | None:
        """Join an open match. Returns the match info or None if not found/full."""
