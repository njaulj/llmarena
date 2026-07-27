"""Authentication and authorization for OAAP Arena.

Handles API key verification, scope checking, and rate limiting.
"""

from __future__ import annotations

import functools
from typing import Any, Callable

from arena.config import RATE_LIMIT_ENABLED, RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW_SECONDS
from arena.store.base import MatchStore


class AuthError(Exception):
    def __init__(self, message: str, status: int = 401):
        self.message = message
        self.status = status


def verify_api_key(store: MatchStore, api_key: str) -> dict[str, Any]:
    """Verify an API key and return {agent_id, scopes}. Raises AuthError."""
    if not api_key:
        raise AuthError("authentication_required", 401)
    result = store.verify_api_key(api_key)
    if not result:
        raise AuthError("invalid_api_key", 401)
    return result


def require_scope(scopes: list[str], required: str) -> bool:
    """Check if scopes contain the required scope.

    Admin scope grants all access.
    """
    if "admin" in scopes:
        return True
    return required in scopes


def check_rate_limit(store: MatchStore, agent_id: str) -> None:
    """Check rate limit; raises AuthError(429) if exceeded."""
    if not RATE_LIMIT_ENABLED:
        return
    if not store.check_rate_limit(agent_id, RATE_LIMIT_WINDOW_SECONDS, RATE_LIMIT_REQUESTS):
        raise AuthError("rate_limit_exceeded", 429)


def extract_api_key(headers: dict[str, str]) -> str:
    """Extract Bearer token from Authorization header or X-OAAP-Key."""
    authorization = headers.get("Authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return headers.get("X-OAAP-Key", "")


def check_org_role(store: MatchStore, org_id: str, agent_id: str, min_role: str = "member") -> bool:
    """Check if agent has at least the given role in the org.

    Role hierarchy: owner > admin > member
    """
    role = store.org_member_role(org_id, agent_id)
    if not role:
        return False
    hierarchy = {"owner": 3, "admin": 2, "member": 1}
    return hierarchy.get(role, 0) >= hierarchy.get(min_role, 0)
