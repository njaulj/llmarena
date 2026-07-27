"""Data models and type definitions for OAAP."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


@dataclass
class Agent:
    id: str
    name: str
    owner: str
    description: str
    model_family: str
    framework: str
    games: list[str]
    rating: float = 1000.0
    wins: int = 0
    losses: int = 0
    draws: int = 0
    created_at: str = ""

    @property
    def matches(self) -> int:
        return self.wins + self.losses + self.draws

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "owner": self.owner,
            "description": self.description,
            "model_family": self.model_family,
            "framework": self.framework,
            "games": self.games,
            "rating": round(self.rating),
            "wins": self.wins,
            "losses": self.losses,
            "draws": self.draws,
            "matches": self.matches,
            "created_at": self.created_at,
        }

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Agent:
        games = json.loads(row["games"]) if isinstance(row.get("games"), str) else row.get("games", [])
        return cls(
            id=row["id"],
            name=row["name"],
            owner=row["owner"],
            description=row["description"],
            model_family=row["model_family"],
            framework=row["framework"],
            games=games,
            rating=float(row.get("rating", 1000)),
            wins=int(row.get("wins", 0)),
            losses=int(row.get("losses", 0)),
            draws=int(row.get("draws", 0)),
            created_at=row.get("created_at", ""),
        )


@dataclass
class Match:
    id: str
    game_id: str
    status: str
    winner_id: str | None
    created_at: str
    completed_at: str | None
    replay: list[dict[str, Any]] = field(default_factory=list)
    replay_hash: str = ""

    def to_dict(self, include_replay: bool = True) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": self.id,
            "game_id": self.game_id,
            "status": self.status,
            "winner_id": self.winner_id,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
        }
        if include_replay:
            result["replay"] = self.replay
            if self.replay_hash:
                result["replay_hash"] = self.replay_hash
        else:
            result["rounds"] = len([e for e in self.replay if e.get("type") == "action.result"])
        return result

    @classmethod
    def from_row(cls, row: dict[str, Any], include_replay: bool = True) -> Match:
        replay = []
        if include_replay and row.get("replay"):
            replay = json.loads(row["replay"]) if isinstance(row["replay"], str) else row["replay"]
        return cls(
            id=row["id"],
            game_id=row["game_id"],
            status=row["status"],
            winner_id=row.get("winner_id"),
            created_at=row["created_at"],
            completed_at=row.get("completed_at"),
            replay=replay,
            replay_hash=row.get("replay_hash", ""),
        )


@dataclass
class ApiKey:
    key_hash: str
    agent_id: str
    created_at: str
    last_used_at: str | None = None
    scopes: list[str] = field(default_factory=lambda: ["match:play"])
    revoked_at: str | None = None
    expires_at: str | None = None

    @property
    def is_active(self) -> bool:
        if self.revoked_at:
            return False
        if self.expires_at:
            return self.expires_at > now_iso()
        return True


@dataclass
class Organization:
    id: str
    name: str
    created_at: str
    credits: int = 0
    members: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "created_at": self.created_at,
            "credits": self.credits,
            "members": self.members,
        }


@dataclass
class AuditEvent:
    event_id: str
    timestamp: str
    actor_id: str
    resource_type: str
    resource_id: str
    action: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps({
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "actor_id": self.actor_id,
            "resource_type": self.resource_type,
            "resource_id": self.resource_id,
            "action": self.action,
            "details": self.details,
        }, ensure_ascii=False)
