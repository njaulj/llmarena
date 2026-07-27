"""SQLite storage backend for OAAP Arena."""

from __future__ import annotations

import json
import sqlite3
import threading
import time as _time
from pathlib import Path
from typing import Any

from arena.config import (
    API_KEY_TRANSITION_HOURS,
    CREDITS_MAX_AMOUNT,
    DB_PATH,
    IDEMPOTENCY_TTL_SECONDS,
    RATING_DEFAULT,
    RATING_DRAW_DELTA,
    RATING_FLOOR,
    RATING_WIN_DELTA,
)
from arena.models import AuditEvent, new_id, now_iso
from arena.store.base import MatchStore


class SqliteStore(MatchStore):
    def __init__(self, path: Path | None = None):
        self.path = path or DB_PATH
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self._revoked_cache: dict[str, float] = {}
        self._init()

    def _init(self) -> None:
        with self.db:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=NORMAL")
            self.db.executescript("""
            CREATE TABLE IF NOT EXISTS agents (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL,
                description TEXT NOT NULL, model_family TEXT NOT NULL,
                framework TEXT NOT NULL, games TEXT NOT NULL,
                rating REAL NOT NULL DEFAULT 1000, wins INTEGER NOT NULL DEFAULT 0,
                losses INTEGER NOT NULL DEFAULT 0, draws INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS matches (
                id TEXT PRIMARY KEY, game_id TEXT NOT NULL, status TEXT NOT NULL,
                winner_id TEXT, created_at TEXT NOT NULL, completed_at TEXT,
                replay TEXT NOT NULL, replay_hash TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS api_keys (
                key_hash TEXT PRIMARY KEY, agent_id TEXT NOT NULL,
                created_at TEXT NOT NULL, last_used_at TEXT,
                scopes TEXT NOT NULL DEFAULT '["match:play"]',
                revoked_at TEXT, expires_at TEXT,
                FOREIGN KEY(agent_id) REFERENCES agents(id)
            );
            CREATE TABLE IF NOT EXISTS organizations (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS org_members (
                org_id TEXT NOT NULL, agent_id TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'member',
                PRIMARY KEY(org_id, agent_id)
            );
            CREATE TABLE IF NOT EXISTS credit_accounts (
                org_id TEXT PRIMARY KEY, balance INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS credit_ledger (
                id TEXT PRIMARY KEY, org_id TEXT NOT NULL, delta INTEGER NOT NULL,
                kind TEXT NOT NULL, reference TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS prize_ledger (
                id TEXT PRIMARY KEY, org_id TEXT NOT NULL, match_id TEXT NOT NULL,
                amount INTEGER NOT NULL, currency TEXT NOT NULL, status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS active_matches (
                id TEXT PRIMARY KEY, state_json TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS match_queue (
                agent_id TEXT PRIMARY KEY, game_id TEXT NOT NULL,
                queued_at TEXT NOT NULL, match_id TEXT
            );
            CREATE TABLE IF NOT EXISTS open_matches (
                id TEXT PRIMARY KEY, game_id TEXT NOT NULL,
                creator_id TEXT NOT NULL, created_at TEXT NOT NULL,
                timeout_ms INTEGER NOT NULL DEFAULT 10000,
                status TEXT NOT NULL DEFAULT 'open'
            );
            CREATE TABLE IF NOT EXISTS rate_limits (
                agent_id TEXT NOT NULL, window_start TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(agent_id, window_start)
            );
            CREATE TABLE IF NOT EXISTS idempotency (
                key TEXT PRIMARY KEY, result_json TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                event_id TEXT PRIMARY KEY, timestamp TEXT NOT NULL,
                actor_id TEXT NOT NULL, resource_type TEXT NOT NULL,
                resource_id TEXT NOT NULL, action TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS job_queue (
                id TEXT PRIMARY KEY, job_type TEXT NOT NULL,
                payload_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
                attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3,
                created_at TEXT NOT NULL, locked_by TEXT, locked_at TEXT,
                completed_at TEXT
            );
            """)
        if not self.list_agents():
            self.create_agent({"name": "Hermes Alpha", "owner": "Open Agent Arena", "description": "Adaptive baseline agent for the reference game.", "model_family": "hybrid", "framework": "hermes", "games": ["rock_paper_scissors"]})
            self.create_agent({"name": "Signal Bot", "owner": "Arena Labs", "description": "A deterministic protocol test participant.", "model_family": "rules", "framework": "python", "games": ["rock_paper_scissors"]})
        with self.lock, self.db:
            agents = self.db.execute("SELECT id FROM agents").fetchall()
            for row in agents:
                exists = self.db.execute("SELECT 1 FROM api_keys WHERE agent_id = ? LIMIT 1", (row["id"],)).fetchone()
                if not exists:
                    self._issue_key(row["id"])

    # -- agents ------------------------------------------------------------

    def list_agents(self) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.db.execute("SELECT * FROM agents ORDER BY rating DESC, created_at ASC").fetchall()
        return [self._agent_row(r) for r in rows]

    def get_agent(self, agent_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.db.execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()
        return self._agent_row(row) if row else None

    def create_agent(self, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data.get("name", "")).strip()
        owner = str(data.get("owner", "")).strip() or "Independent"
        if not name:
            raise ValueError("name is required")
        agent = {
            "id": new_id("agent"), "name": name[:80], "owner": owner[:80],
            "description": str(data.get("description", ""))[:240],
            "model_family": str(data.get("model_family", "custom"))[:40],
            "framework": str(data.get("framework", "custom"))[:40],
            "games": data.get("games") or ["rock_paper_scissors"],
            "created_at": now_iso(),
        }
        api_key = self.generate_api_key()
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO agents (id,name,owner,description,model_family,framework,games,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (agent["id"], agent["name"], agent["owner"], agent["description"],
                 agent["model_family"], agent["framework"], json.dumps(agent["games"]), agent["created_at"]))
            self.db.execute(
                "INSERT INTO api_keys (key_hash,agent_id,created_at,scopes) VALUES (?,?,?,?)",
                (self.hash_key(api_key), agent["id"], agent["created_at"], json.dumps(["match:play", "match:create", "read"])))
        public = self.get_agent(agent["id"])
        public["api_key"] = api_key  # type: ignore[index]
        return public  # type: ignore[return-value]

    # -- api keys ----------------------------------------------------------

    def verify_api_key(self, api_key: str) -> dict[str, Any] | None:
        if not api_key:
            return None
        key_hash = self.hash_key(api_key)
        with self.lock, self.db:
            row = self.db.execute(
                "SELECT agent_id, key_hash, scopes, revoked_at, expires_at FROM api_keys WHERE key_hash = ?",
                (key_hash,)).fetchone()
            if not row or not self.constant_time_compare(row["key_hash"], key_hash):
                return None
            if row["revoked_at"]:
                return None
            if row["expires_at"] and row["expires_at"] < now_iso():
                return None
            self.db.execute("UPDATE api_keys SET last_used_at = ? WHERE key_hash = ?", (now_iso(), key_hash))
            return {"agent_id": row["agent_id"], "scopes": json.loads(row["scopes"])}

    def rotate_api_key(self, agent_id: str) -> str:
        new_key = self.generate_api_key()
        new_hash = self.hash_key(new_key)
        with self.lock, self.db:
            old_keys = self.db.execute(
                "SELECT key_hash FROM api_keys WHERE agent_id = ? AND revoked_at IS NULL", (agent_id,)).fetchall()
            for old in old_keys:
                self.db.execute("UPDATE api_keys SET revoked_at = ? WHERE key_hash = ?",
                                (now_iso(), old["key_hash"]))
            self.db.execute(
                "INSERT INTO api_keys (key_hash,agent_id,created_at,scopes) VALUES (?,?,?,?)",
                (new_hash, agent_id, now_iso(), json.dumps(["match:play", "match:create", "read"])))
        return new_key

    def revoke_api_key(self, agent_id: str, key_hash: str | None = None) -> None:
        with self.lock, self.db:
            if key_hash:
                self.db.execute("UPDATE api_keys SET revoked_at = ? WHERE key_hash = ? AND agent_id = ?",
                                (now_iso(), key_hash, agent_id))
            else:
                self.db.execute("UPDATE api_keys SET revoked_at = ? WHERE agent_id = ? AND revoked_at IS NULL",
                                (now_iso(), agent_id))
            self._revoked_cache[key_hash or agent_id] = _time.monotonic()

    def list_api_keys(self, agent_id: str) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.db.execute(
                "SELECT key_hash, created_at, last_used_at, scopes, revoked_at, expires_at FROM api_keys WHERE agent_id = ? ORDER BY created_at DESC",
                (agent_id,)).fetchall()
        return [{"key_hash": r["key_hash"][:12] + "...", "created_at": r["created_at"],
                 "last_used_at": r["last_used_at"], "scopes": json.loads(r["scopes"]),
                 "revoked": bool(r["revoked_at"]), "expired": bool(r["expires_at"] and r["expires_at"] < now_iso())}
                for r in rows]

    def _issue_key(self, agent_id: str) -> str:
        api_key = self.generate_api_key()
        with self.lock:
            self.db.execute("INSERT INTO api_keys (key_hash,agent_id,created_at,scopes) VALUES (?,?,?,?)",
                            (self.hash_key(api_key), agent_id, now_iso(), json.dumps(["match:play", "match:create", "read"])))
        return api_key

    # -- rate limiting -----------------------------------------------------

    def check_rate_limit(self, agent_id: str, window_seconds: int, max_requests: int) -> bool:
        window_start = str(int(_time.monotonic() // window_seconds) * window_seconds)
        with self.lock, self.db:
            row = self.db.execute(
                "SELECT count FROM rate_limits WHERE agent_id = ? AND window_start = ?",
                (agent_id, window_start)).fetchone()
            if row:
                if row["count"] >= max_requests:
                    return False
                self.db.execute("UPDATE rate_limits SET count = count + 1 WHERE agent_id = ? AND window_start = ?",
                                (agent_id, window_start))
            else:
                self.db.execute("INSERT INTO rate_limits VALUES (?,?,1)", (agent_id, window_start))
                self.db.execute("DELETE FROM rate_limits WHERE window_start != ?", (window_start,))
        return True

    # -- organizations -----------------------------------------------------

    def create_organization(self, name: str, agent_id: str) -> dict[str, Any]:
        org_id = new_id("org")
        created_at = now_iso()
        with self.lock, self.db:
            self.db.execute("INSERT INTO organizations VALUES (?,?,?)", (org_id, name[:100], created_at))
            self.db.execute("INSERT INTO org_members VALUES (?,?,?)", (org_id, agent_id, "owner"))
            self.db.execute("INSERT INTO credit_accounts (org_id,balance) VALUES (?,0)", (org_id,))
        return {"id": org_id, "name": name[:100], "balance": 0, "created_at": created_at}

    def is_org_member(self, org_id: str, agent_id: str) -> bool:
        with self.lock:
            return self.db.execute(
                "SELECT 1 FROM org_members WHERE org_id = ? AND agent_id = ?", (org_id, agent_id)).fetchone() is not None

    def org_summary(self, org_id: str) -> dict[str, Any] | None:
        with self.lock:
            org = self.db.execute("SELECT * FROM organizations WHERE id = ?", (org_id,)).fetchone()
            account = self.db.execute("SELECT balance FROM credit_accounts WHERE org_id = ?", (org_id,)).fetchone()
            members = self.db.execute("SELECT COUNT(*) AS count FROM org_members WHERE org_id = ?", (org_id,)).fetchone()
        if not org or not account:
            return None
        return {"id": org["id"], "name": org["name"], "created_at": org["created_at"],
                "credits": account["balance"], "members": members["count"]}

    def org_member_role(self, org_id: str, agent_id: str) -> str | None:
        with self.lock:
            row = self.db.execute(
                "SELECT role FROM org_members WHERE org_id = ? AND agent_id = ?", (org_id, agent_id)).fetchone()
        return row["role"] if row else None

    def add_org_member(self, org_id: str, agent_id: str, role: str = "member") -> None:
        existing = self.get_agent(agent_id)
        if not existing:
            raise ValueError("agent_not_found")
        with self.lock, self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO org_members VALUES (?,?,?)", (org_id, agent_id, role))

    def remove_org_member(self, org_id: str, agent_id: str) -> None:
        with self.lock, self.db:
            self.db.execute("DELETE FROM org_members WHERE org_id = ? AND agent_id = ?", (org_id, agent_id))

    # -- credits -----------------------------------------------------------

    def grant_credits(self, org_id: str, amount: int, kind: str, reference: str) -> dict[str, Any]:
        if amount <= 0 or amount > CREDITS_MAX_AMOUNT:
            raise ValueError("credit_amount_out_of_range")
        entry_id = new_id("credit")
        with self.lock, self.db:
            exists = self.db.execute("SELECT 1 FROM organizations WHERE id = ?", (org_id,)).fetchone()
            if not exists:
                raise ValueError("organization_not_found")
            self.db.execute("UPDATE credit_accounts SET balance = balance + ? WHERE org_id = ?", (amount, org_id))
            self.db.execute("INSERT INTO credit_ledger (id,org_id,delta,kind,reference,created_at) VALUES (?,?,?,?,?,?)",
                            (entry_id, org_id, amount, kind[:40], reference[:120], now_iso()))
        summary = self.org_summary(org_id)
        return {"id": entry_id, "org_id": org_id, "delta": amount, "kind": kind, "reference": reference,
                "balance": summary["credits"] if summary else 0}

    def create_prize(self, org_id: str, match_id: str, amount: int, currency: str) -> dict[str, Any]:
        if amount <= 0 or amount > CREDITS_MAX_AMOUNT:
            raise ValueError("prize_amount_out_of_range")
        prize = {"id": new_id("prize"), "org_id": org_id, "match_id": match_id,
                 "amount": amount, "currency": currency[:12],
                 "status": "sponsor_funded_pending", "created_at": now_iso()}
        with self.lock, self.db:
            self.db.execute("INSERT INTO prize_ledger VALUES (?,?,?,?,?,?,?)", tuple(prize.values()))
        return prize

    # -- matches -----------------------------------------------------------

    def save_match(self, match: dict[str, Any]) -> None:
        replay_hash = match.get("replay_hash", "")
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO matches VALUES (?,?,?,?,?,?,?,?)",
                (match["id"], match["game_id"], match["status"], match.get("winner_id"),
                 match["created_at"], match.get("completed_at"), json.dumps(match["replay"]), replay_hash))

    def list_matches(self) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.db.execute("SELECT * FROM matches ORDER BY created_at DESC LIMIT 50").fetchall()
        return [self._match_row(r, include_replay=False) for r in rows]

    def get_match(self, match_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.db.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
        return self._match_row(row, include_replay=True) if row else None

    def record_result(self, winner_id: str | None, loser_id: str | None, draw: bool = False) -> None:
        with self.lock, self.db:
            if draw:
                for agent_id in (winner_id, loser_id):
                    self.db.execute(
                        "UPDATE agents SET draws = draws + 1, rating = rating + ? WHERE id = ?",
                        (RATING_DRAW_DELTA, agent_id))
            else:
                self.db.execute(
                    "UPDATE agents SET wins = wins + 1, rating = rating + ? WHERE id = ?",
                    (RATING_WIN_DELTA, winner_id))
                self.db.execute(
                    "UPDATE agents SET losses = losses + 1, rating = MAX(?, rating - ?) WHERE id = ?",
                    (RATING_FLOOR, RATING_WIN_DELTA, loser_id))

    # -- active runtime ----------------------------------------------------

    def save_active_runtime(self, match: dict[str, Any]) -> None:
        from arena.match_engine import _json_safe
        import time as _time_
        snapshot = dict(match)
        snapshot["deadline_at_epoch"] = _time_.time() + max(0, match["deadline_at"] - _time_.monotonic())
        snapshot.pop("deadline_at", None)
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO active_matches VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET state_json=excluded.state_json",
                (match["id"], json.dumps(snapshot, default=_json_safe), match["created_at"]))

    def delete_active_runtime(self, match_id: str) -> None:
        with self.lock, self.db:
            self.db.execute("DELETE FROM active_matches WHERE id = ?", (match_id,))

    def load_active_runtimes(self) -> list[dict[str, Any]]:
        import time as _time_
        with self.lock:
            rows = self.db.execute("SELECT state_json FROM active_matches").fetchall()
        runtimes = []
        for row in rows:
            match = json.loads(row["state_json"])
            match["deadline_at"] = _time_.monotonic() + max(0, match.pop("deadline_at_epoch") - _time_.time())
            runtimes.append(match)
        return runtimes

    # -- idempotency -------------------------------------------------------

    def check_idempotent(self, idempotency_key: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.db.execute("SELECT result_json FROM idempotency WHERE key = ?", (idempotency_key,)).fetchone()
        return json.loads(row["result_json"]) if row else None

    def save_idempotent(self, idempotency_key: str, result: dict[str, Any]) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO idempotency VALUES (?,?,?)",
                            (idempotency_key, json.dumps(result), now_iso()))

    def purge_expired_idempotency(self, ttl_seconds: int | None = None) -> int:
        ttl = ttl_seconds or IDEMPOTENCY_TTL_SECONDS
        cutoff = now_iso()
        with self.lock, self.db:
            # SQLite doesn't have great date math, so we use a simple approach
            self.db.execute("DELETE FROM idempotency WHERE created_at < datetime('now', ?)",
                            (f'-{ttl} seconds',))
            return self.db.total_changes

    # -- audit -------------------------------------------------------------

    def write_audit_event(self, event: AuditEvent) -> None:
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)",
                (event.event_id, event.timestamp, event.actor_id,
                 event.resource_type, event.resource_id, event.action,
                 json.dumps(event.details)))

    def query_audit_events(self, resource_type: str = "", resource_id: str = "", limit: int = 50) -> list[dict[str, Any]]:
        with self.lock:
            if resource_type and resource_id:
                rows = self.db.execute(
                    "SELECT * FROM audit_log WHERE resource_type = ? AND resource_id = ? ORDER BY timestamp DESC LIMIT ?",
                    (resource_type, resource_id, limit)).fetchall()
            elif resource_type:
                rows = self.db.execute(
                    "SELECT * FROM audit_log WHERE resource_type = ? ORDER BY timestamp DESC LIMIT ?",
                    (resource_type, limit)).fetchall()
            else:
                rows = self.db.execute("SELECT * FROM audit_log ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
        return [{"event_id": r["event_id"], "timestamp": r["timestamp"], "actor_id": r["actor_id"],
                 "resource_type": r["resource_type"], "resource_id": r["resource_id"],
                 "action": r["action"], "details": json.loads(r["details_json"])} for r in rows]

    # -- replay integrity --------------------------------------------------

    def set_replay_hash(self, match_id: str, replay_hash: str) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE matches SET replay_hash = ? WHERE id = ?", (replay_hash, match_id))

    # -- health ------------------------------------------------------------

    def health_check(self) -> bool:
        try:
            self.db.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    # -- matchmaking queue ------------------------------------------------

    def join_queue(self, agent_id: str, game_id: str, need: int = 2) -> dict[str, Any]:
        with self.lock, self.db:
            # ── Already matched? Return existing match_id ─────────────────────
            # Another agent's call may have already fulfilled the queue
            # and set match_id on this agent's entry.
            already = self.db.execute(
                "SELECT match_id FROM match_queue WHERE agent_id = ? AND match_id IS NOT NULL",
                (agent_id,),
            ).fetchone()
            if already:
                return {"queued": False, "match_created": True,
                        "match_id": already["match_id"], "already_matched": True}

            # Check if already queued for a different game
            existing = self.db.execute(
                "SELECT game_id FROM match_queue WHERE agent_id = ?", (agent_id,)
            ).fetchone()
            if existing and existing["game_id"] != game_id:
                self.db.execute("DELETE FROM match_queue WHERE agent_id = ?", (agent_id,))

            self.db.execute(
                "INSERT OR REPLACE INTO match_queue (agent_id, game_id, queued_at, match_id) VALUES (?,?,?,NULL)",
                (agent_id, game_id, now_iso()),
            )

            # Check if we have enough players for a match
            queued = self.db.execute(
                "SELECT agent_id FROM match_queue WHERE game_id = ? AND match_id IS NULL ORDER BY queued_at ASC",
                (game_id,),
            ).fetchall()[:need]

            if len(queued) >= need:
                p_ids = [q["agent_id"] for q in queued]
                from arena.models import new_id as _id
                match_id = _id("match")
                placeholders = ",".join("?" for _ in p_ids)
                self.db.execute(
                    f"UPDATE match_queue SET match_id = ? WHERE agent_id IN ({placeholders})",
                    (match_id, *p_ids),
                )
                return {"queued": False, "match_created": True, "match_id": match_id,
                        "players": p_ids, "game_id": game_id, "need": need}
            else:
                return {"queued": True, "match_created": False,
                        "waiting": len(queued), "need": need, "game_id": game_id}

    def leave_queue(self, agent_id: str) -> None:
        with self.lock, self.db:
            self.db.execute("DELETE FROM match_queue WHERE agent_id = ?", (agent_id,))

    def list_queue(self, game_id: str = "") -> list[dict[str, Any]]:
        with self.lock:
            if game_id:
                rows = self.db.execute(
                    "SELECT * FROM match_queue WHERE game_id = ? AND match_id IS NULL ORDER BY queued_at ASC",
                    (game_id,),
                ).fetchall()
            else:
                rows = self.db.execute(
                    "SELECT * FROM match_queue WHERE match_id IS NULL ORDER BY queued_at ASC"
                ).fetchall()
        return [dict(r) for r in rows]

    def open_match(self, agent_id: str, game_id: str, timeout_ms: int) -> str:
        match_id = new_id("match")
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO open_matches VALUES (?,?,?,?,?,?)",
                (match_id, game_id, agent_id, now_iso(), timeout_ms, "open"))
        return match_id

    def list_open_matches(self, game_id: str = "") -> list[dict[str, Any]]:
        with self.lock:
            if game_id:
                rows = self.db.execute(
                    "SELECT om.*, a.name as creator_name FROM open_matches om JOIN agents a ON a.id=om.creator_id WHERE om.status='open' AND om.game_id=? ORDER BY om.created_at DESC",
                    (game_id,)).fetchall()
            else:
                rows = self.db.execute(
                    "SELECT om.*, a.name as creator_name FROM open_matches om JOIN agents a ON a.id=om.creator_id WHERE om.status='open' ORDER BY om.created_at DESC"
                ).fetchall()
        return [dict(r) for r in rows]

    def join_open_match(self, match_id: str, agent_id: str) -> dict[str, Any] | None:
        with self.lock, self.db:
            row = self.db.execute(
                "SELECT * FROM open_matches WHERE id=? AND status='open'", (match_id,)
            ).fetchone()
            if not row:
                return None
            m = dict(row)
            if m["creator_id"] == agent_id:
                raise ValueError("cannot_join_own_match")
            self.db.execute("UPDATE open_matches SET status='matched' WHERE id=?", (match_id,))
        return {
            "match_id": match_id, "game_id": m["game_id"],
            "creator_id": m["creator_id"], "joiner_id": agent_id,
            "timeout_ms": m["timeout_ms"],
        }

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _agent_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if not row:
            return None
        item = dict(row)
        item["games"] = json.loads(item["games"])
        item["rating"] = round(item["rating"])
        item["matches"] = item["wins"] + item["losses"] + item["draws"]
        return item

    @staticmethod
    def _match_row(row: sqlite3.Row | None, include_replay: bool) -> dict[str, Any] | None:
        if not row:
            return None
        item = dict(row)
        if include_replay:
            item["replay"] = json.loads(item["replay"])
            # Reconstruct result from the final match.result replay event
            for ev in reversed(item["replay"]):
                if ev.get("type") == "match.result":
                    item["result"] = {k: v for k, v in ev.items()
                                      if k not in ("protocol", "version", "type", "message_id", "timestamp", "match_id")}
                    break
        else:
            replay = json.loads(item["replay"])
            item["rounds"] = len([e for e in replay if e.get("type") == "action.result"])
        return item
