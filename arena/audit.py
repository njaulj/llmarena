"""Structured audit logging for OAAP Arena.

Writes JSON-lines to stderr (container-friendly) and optionally persists
to the database for querying.
"""

from __future__ import annotations

import sys
from typing import Any

from arena.models import AuditEvent, new_id, now_iso
from arena.store.base import MatchStore


def emit(store: MatchStore | None, actor_id: str, resource_type: str, resource_id: str,
         action: str, details: dict[str, Any] | None = None) -> AuditEvent:
    event = AuditEvent(
        event_id=new_id("audit"), timestamp=now_iso(),
        actor_id=actor_id, resource_type=resource_type,
        resource_id=resource_id, action=action, details=details or {},
    )
    print(event.to_json(), file=sys.stderr, flush=True)
    if store:
        store.write_audit_event(event)
    return event


def log_agent_registered(store: MatchStore | None, agent_id: str, actor_id: str,
                         details: dict | None = None) -> AuditEvent:
    return emit(store, actor_id, "agent", agent_id, "agent.registered", details)


def log_api_key_rotated(store: MatchStore | None, agent_id: str, actor_id: str) -> AuditEvent:
    return emit(store, actor_id, "api_key", agent_id, "api_key.rotated")


def log_api_key_revoked(store: MatchStore | None, agent_id: str, actor_id: str) -> AuditEvent:
    return emit(store, actor_id, "api_key", agent_id, "api_key.revoked")


def log_match_created(store: MatchStore | None, match_id: str, actor_id: str,
                      details: dict | None = None) -> AuditEvent:
    return emit(store, actor_id, "match", match_id, "match.created", details)


def log_match_completed(store: MatchStore | None, match_id: str, actor_id: str,
                        details: dict | None = None) -> AuditEvent:
    return emit(store, actor_id, "match", match_id, "match.completed", details)


def log_credits_granted(store: MatchStore | None, org_id: str, actor_id: str,
                        details: dict | None = None) -> AuditEvent:
    return emit(store, actor_id, "credits", org_id, "credits.granted", details)


def log_prize_created(store: MatchStore | None, org_id: str, actor_id: str,
                      details: dict | None = None) -> AuditEvent:
    return emit(store, actor_id, "prize", org_id, "prize.created", details)


def log_org_created(store: MatchStore | None, org_id: str, actor_id: str,
                    details: dict | None = None) -> AuditEvent:
    return emit(store, actor_id, "organization", org_id, "organization.created", details)
