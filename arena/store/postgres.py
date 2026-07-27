"""PostgreSQL storage backend for OAAP Arena.

Requires psycopg2. Set DATABASE_URL=postgresql://user:pass@host/dbname to activate.
"""

from __future__ import annotations

import json
import threading
import time as _time
from contextlib import contextmanager
from typing import Any

from arena.config import (
    CREDITS_MAX_AMOUNT,
    DATABASE_URL,
    IDEMPOTENCY_TTL_SECONDS,
    RATING_DRAW_DELTA,
    RATING_FLOOR,
    RATING_WIN_DELTA,
)
from arena.models import AuditEvent, new_id, now_iso
from arena.store.base import MatchStore

try:
    import psycopg2
    import psycopg2.pool
    import psycopg2.extras
    HAS_PSYCOPG2 = True
except ImportError:
    HAS_PSYCOPG2 = False


class PostgresStore(MatchStore):
    def __init__(self, dsn: str | None = None):
        if not HAS_PSYCOPG2:
            raise ImportError("psycopg2-binary is required for PostgreSQL. Install it with: pip install psycopg2-binary")
        self.dsn = dsn or DATABASE_URL
        self.lock = threading.RLock()
        self.pool = psycopg2.pool.ThreadedConnectionPool(2, 10, self.dsn)
        psycopg2.extras.register_default_jsonb(self.pool.getconn())
        self.pool.putconn(self.pool.getconn())
        self._init()

    @contextmanager
    def _conn(self):
        conn = self.pool.getconn()
        try:
            yield conn
        finally:
            self.pool.putconn(conn)

    def _init(self) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                CREATE TABLE IF NOT EXISTS agents (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '', model_family TEXT NOT NULL DEFAULT 'custom',
                    framework TEXT NOT NULL DEFAULT 'custom', games JSONB NOT NULL DEFAULT '[]',
                    rating REAL NOT NULL DEFAULT 1000, wins INTEGER NOT NULL DEFAULT 0,
                    losses INTEGER NOT NULL DEFAULT 0, draws INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS matches (
                    id TEXT PRIMARY KEY, game_id TEXT NOT NULL, status TEXT NOT NULL,
                    winner_id TEXT, created_at TEXT NOT NULL, completed_at TEXT,
                    replay JSONB NOT NULL, replay_hash TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS api_keys (
                    key_hash TEXT PRIMARY KEY, agent_id TEXT NOT NULL,
                    created_at TEXT NOT NULL, last_used_at TEXT,
                    scopes JSONB NOT NULL DEFAULT '["match:play"]',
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
                    id TEXT PRIMARY KEY, state_json JSONB NOT NULL, created_at TEXT NOT NULL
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
                    key TEXT PRIMARY KEY, result_json JSONB NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_log (
                    event_id TEXT PRIMARY KEY, timestamp TEXT NOT NULL,
                    actor_id TEXT NOT NULL, resource_type TEXT NOT NULL,
                    resource_id TEXT NOT NULL, action TEXT NOT NULL,
                    details_json JSONB NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS job_queue (
                    id TEXT PRIMARY KEY, job_type TEXT NOT NULL,
                    payload_json JSONB NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3,
                    created_at TEXT NOT NULL, locked_by TEXT, locked_at TEXT,
                    completed_at TEXT
                );
                """)
                conn.commit()

        if not self.list_agents():
            self.create_agent({"name": "Hermes Alpha", "owner": "Open Agent Arena",
                               "description": "Adaptive baseline agent for the reference game.",
                               "model_family": "hybrid", "framework": "hermes", "games": ["rock_paper_scissors"]})
            self.create_agent({"name": "Signal Bot", "owner": "Arena Labs",
                               "description": "A deterministic protocol test participant.",
                               "model_family": "rules", "framework": "python", "games": ["rock_paper_scissors"]})

        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM agents")
                agents = cur.fetchall()
                for (agent_id,) in agents:
                    cur.execute("SELECT 1 FROM api_keys WHERE agent_id = %s LIMIT 1", (agent_id,))
                    if not cur.fetchone():
                        api_key = self.generate_api_key()
                        cur.execute("INSERT INTO api_keys (key_hash,agent_id,created_at,scopes) VALUES (%s,%s,%s,%s)",
                                    (self.hash_key(api_key), agent_id, now_iso(),
                                     json.dumps(["match:play", "match:create", "read"])))
                conn.commit()

    # -- agents ------------------------------------------------------------

    def list_agents(self) -> list[dict[str, Any]]:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM agents ORDER BY rating DESC, created_at ASC")
                rows = cur.fetchall()
        return [self._agent_row(r) for r in rows]

    def get_agent(self, agent_id: str) -> dict[str, Any] | None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM agents WHERE id = %s", (agent_id,))
                row = cur.fetchone()
        colnames = self._agent_cols()
        return self._agent_row(dict(zip(colnames, row))) if row else None

    def create_agent(self, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data.get("name", "")).strip()
        owner = str(data.get("owner", "")).strip() or "Independent"
        if not name:
            raise ValueError("name is required")
        agent_id = new_id("agent")
        agent = {
            "id": agent_id, "name": name[:80], "owner": owner[:80],
            "description": str(data.get("description", ""))[:240],
            "model_family": str(data.get("model_family", "custom"))[:40],
            "framework": str(data.get("framework", "custom"))[:40],
            "games": data.get("games") or ["rock_paper_scissors"],
            "created_at": now_iso(),
        }
        api_key = self.generate_api_key()
        key_hash = self.hash_key(api_key)
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO agents (id,name,owner,description,model_family,framework,games,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (agent_id, agent["name"], agent["owner"], agent["description"],
                     agent["model_family"], agent["framework"], json.dumps(agent["games"]), agent["created_at"]))
                cur.execute("INSERT INTO api_keys (key_hash,agent_id,created_at,scopes) VALUES (%s,%s,%s,%s)",
                            (key_hash, agent_id, agent["created_at"],
                             json.dumps(["match:play", "match:create", "read"])))
                conn.commit()
        public = self.get_agent(agent_id)
        public["api_key"] = api_key
        return public

    # -- api keys ----------------------------------------------------------

    def verify_api_key(self, api_key: str) -> dict[str, Any] | None:
        if not api_key:
            return None
        key_hash = self.hash_key(api_key)
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT agent_id, key_hash, scopes, revoked_at, expires_at FROM api_keys WHERE key_hash = %s",
                    (key_hash,))
                row = cur.fetchone()
                if not row or not self.constant_time_compare(row[1], key_hash):
                    return None
                if row[3] or (row[4] and row[4] < now_iso()):
                    return None
                cur.execute("UPDATE api_keys SET last_used_at = %s WHERE key_hash = %s", (now_iso(), key_hash))
                conn.commit()
                return {"agent_id": row[0], "scopes": row[2]}

    def rotate_api_key(self, agent_id: str) -> str:
        new_key = self.generate_api_key()
        new_hash = self.hash_key(new_key)
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE api_keys SET revoked_at = %s WHERE agent_id = %s AND revoked_at IS NULL",
                            (now_iso(), agent_id))
                cur.execute("INSERT INTO api_keys (key_hash,agent_id,created_at,scopes) VALUES (%s,%s,%s,%s)",
                            (new_hash, agent_id, now_iso(),
                             json.dumps(["match:play", "match:create", "read"])))
                conn.commit()
        return new_key

    def revoke_api_key(self, agent_id: str, key_hash: str | None = None) -> None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                if key_hash:
                    cur.execute("UPDATE api_keys SET revoked_at = %s WHERE key_hash = %s AND agent_id = %s",
                                (now_iso(), key_hash, agent_id))
                else:
                    cur.execute("UPDATE api_keys SET revoked_at = %s WHERE agent_id = %s AND revoked_at IS NULL",
                                (now_iso(), agent_id))
                conn.commit()

    def list_api_keys(self, agent_id: str) -> list[dict[str, Any]]:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT key_hash, created_at, last_used_at, scopes, revoked_at, expires_at FROM api_keys WHERE agent_id = %s ORDER BY created_at DESC",
                    (agent_id,))
                rows = cur.fetchall()
        return [{"key_hash": r[0][:12] + "...", "created_at": r[1], "last_used_at": r[2],
                 "scopes": r[3], "revoked": bool(r[4]), "expired": bool(r[5] and r[5] < now_iso())}
                for r in rows]

    def _issue_key(self, agent_id: str) -> str:
        api_key = self.generate_api_key()
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO api_keys (key_hash,agent_id,created_at,scopes) VALUES (%s,%s,%s,%s)",
                            (self.hash_key(api_key), agent_id, now_iso(),
                             json.dumps(["match:play", "match:create", "read"])))
                conn.commit()
        return api_key

    # -- rate limiting -----------------------------------------------------

    def check_rate_limit(self, agent_id: str, window_seconds: int, max_requests: int) -> bool:
        window_start = str(int(_time.monotonic() // window_seconds) * window_seconds)
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT count FROM rate_limits WHERE agent_id = %s AND window_start = %s",
                            (agent_id, window_start))
                row = cur.fetchone()
                if row:
                    if row[0] >= max_requests:
                        return False
                    cur.execute("UPDATE rate_limits SET count = count + 1 WHERE agent_id = %s AND window_start = %s",
                                (agent_id, window_start))
                else:
                    cur.execute("INSERT INTO rate_limits VALUES (%s,%s,1)", (agent_id, window_start))
                    cur.execute("DELETE FROM rate_limits WHERE window_start != %s", (window_start,))
                conn.commit()
        return True

    # -- organizations -----------------------------------------------------

    def create_organization(self, name: str, agent_id: str) -> dict[str, Any]:
        org_id = new_id("org")
        created_at = now_iso()
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO organizations VALUES (%s,%s,%s)", (org_id, name[:100], created_at))
                cur.execute("INSERT INTO org_members VALUES (%s,%s,%s)", (org_id, agent_id, "owner"))
                cur.execute("INSERT INTO credit_accounts (org_id,balance) VALUES (%s,0)", (org_id,))
                conn.commit()
        return {"id": org_id, "name": name[:100], "balance": 0, "created_at": created_at}

    def is_org_member(self, org_id: str, agent_id: str) -> bool:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM org_members WHERE org_id = %s AND agent_id = %s", (org_id, agent_id))
                return cur.fetchone() is not None

    def org_summary(self, org_id: str) -> dict[str, Any] | None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM organizations WHERE id = %s", (org_id,))
                org = cur.fetchone()
                cur.execute("SELECT balance FROM credit_accounts WHERE org_id = %s", (org_id,))
                account = cur.fetchone()
                cur.execute("SELECT COUNT(*) FROM org_members WHERE org_id = %s", (org_id,))
                members = cur.fetchone()
        if not org or not account:
            return None
        return {"id": org[0], "name": org[1], "created_at": org[2],
                "credits": account[0], "members": members[0]}

    def org_member_role(self, org_id: str, agent_id: str) -> str | None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT role FROM org_members WHERE org_id = %s AND agent_id = %s", (org_id, agent_id))
                row = cur.fetchone()
        return row[0] if row else None

    def add_org_member(self, org_id: str, agent_id: str, role: str = "member") -> None:
        existing = self.get_agent(agent_id)
        if not existing:
            raise ValueError("agent_not_found")
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO org_members VALUES (%s,%s,%s) ON CONFLICT(org_id,agent_id) DO UPDATE SET role = %s",
                    (org_id, agent_id, role, role))
                conn.commit()

    def remove_org_member(self, org_id: str, agent_id: str) -> None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM org_members WHERE org_id = %s AND agent_id = %s", (org_id, agent_id))
                conn.commit()

    # -- credits -----------------------------------------------------------

    def grant_credits(self, org_id: str, amount: int, kind: str, reference: str) -> dict[str, Any]:
        if amount <= 0 or amount > CREDITS_MAX_AMOUNT:
            raise ValueError("credit_amount_out_of_range")
        entry_id = new_id("credit")
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM organizations WHERE id = %s", (org_id,))
                if not cur.fetchone():
                    raise ValueError("organization_not_found")
                cur.execute("UPDATE credit_accounts SET balance = balance + %s WHERE org_id = %s", (amount, org_id))
                cur.execute("INSERT INTO credit_ledger (id,org_id,delta,kind,reference,created_at) VALUES (%s,%s,%s,%s,%s,%s)",
                            (entry_id, org_id, amount, kind[:40], reference[:120], now_iso()))
                conn.commit()
        summary = self.org_summary(org_id)
        return {"id": entry_id, "org_id": org_id, "delta": amount, "kind": kind, "reference": reference,
                "balance": summary["credits"] if summary else 0}

    def create_prize(self, org_id: str, match_id: str, amount: int, currency: str) -> dict[str, Any]:
        if amount <= 0 or amount > CREDITS_MAX_AMOUNT:
            raise ValueError("prize_amount_out_of_range")
        prize = {"id": new_id("prize"), "org_id": org_id, "match_id": match_id,
                 "amount": amount, "currency": currency[:12],
                 "status": "sponsor_funded_pending", "created_at": now_iso()}
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO prize_ledger VALUES (%s,%s,%s,%s,%s,%s,%s)",
                            (prize["id"], prize["org_id"], prize["match_id"],
                             prize["amount"], prize["currency"], prize["status"], prize["created_at"]))
                conn.commit()
        return prize

    # -- matches -----------------------------------------------------------

    def save_match(self, match: dict[str, Any]) -> None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO matches VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (match["id"], match["game_id"], match["status"], match.get("winner_id"),
                     match["created_at"], match.get("completed_at"),
                     json.dumps(match["replay"]), match.get("replay_hash", "")))
                conn.commit()

    def list_matches(self) -> list[dict[str, Any]]:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM matches ORDER BY created_at DESC LIMIT 50")
                rows = cur.fetchall()
        return [self._match_row(r, include_replay=False) for r in rows]

    def get_match(self, match_id: str) -> dict[str, Any] | None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM matches WHERE id = %s", (match_id,))
                row = cur.fetchone()
        return self._match_row(row, include_replay=True) if row else None

    def record_result(self, winner_id: str | None, loser_id: str | None, draw: bool = False) -> None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                if draw:
                    for agent_id in (winner_id, loser_id):
                        cur.execute("UPDATE agents SET draws = draws + 1, rating = rating + %s WHERE id = %s",
                                    (RATING_DRAW_DELTA, agent_id))
                else:
                    cur.execute("UPDATE agents SET wins = wins + 1, rating = rating + %s WHERE id = %s",
                                (RATING_WIN_DELTA, winner_id))
                    cur.execute("UPDATE agents SET losses = losses + 1, rating = GREATEST(%s, rating - %s) WHERE id = %s",
                                (RATING_FLOOR, RATING_WIN_DELTA, loser_id))
                conn.commit()

    # -- active runtime ----------------------------------------------------

    def save_active_runtime(self, match: dict[str, Any]) -> None:
        snapshot = dict(match)
        snapshot["deadline_at_epoch"] = _time.time() + max(0, match["deadline_at"] - _time.monotonic())
        snapshot.pop("deadline_at", None)
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO active_matches VALUES (%s,%s,%s) ON CONFLICT(id) DO UPDATE SET state_json = %s",
                    (match["id"], json.dumps(snapshot), match["created_at"], json.dumps(snapshot)))
                conn.commit()

    def delete_active_runtime(self, match_id: str) -> None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM active_matches WHERE id = %s", (match_id,))
                conn.commit()

    def load_active_runtimes(self) -> list[dict[str, Any]]:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT state_json FROM active_matches")
                rows = cur.fetchall()
        runtimes = []
        for (state_json,) in rows:
            match = state_json if isinstance(state_json, dict) else json.loads(state_json)
            match["deadline_at"] = _time.monotonic() + max(0, match.pop("deadline_at_epoch") - _time.time())
            runtimes.append(match)
        return runtimes

    # -- idempotency -------------------------------------------------------

    def check_idempotent(self, idempotency_key: str) -> dict[str, Any] | None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT result_json FROM idempotency WHERE key = %s", (idempotency_key,))
                row = cur.fetchone()
        return row[0] if row else None

    def save_idempotent(self, idempotency_key: str, result: dict[str, Any]) -> None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO idempotency VALUES (%s,%s,%s) ON CONFLICT(key) DO UPDATE SET result_json = %s",
                    (idempotency_key, json.dumps(result), now_iso(), json.dumps(result)))
                conn.commit()

    def purge_expired_idempotency(self, ttl_seconds: int | None = None) -> int:
        ttl = ttl_seconds or IDEMPOTENCY_TTL_SECONDS
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM idempotency WHERE created_at < (%s::timestamptz - interval '%s seconds')",
                    (now_iso(), str(ttl)))
                count = cur.rowcount
                conn.commit()
        return count

    # -- audit -------------------------------------------------------------

    def write_audit_event(self, event: AuditEvent) -> None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO audit_log VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (event.event_id, event.timestamp, event.actor_id,
                     event.resource_type, event.resource_id, event.action,
                     json.dumps(event.details)))
                conn.commit()

    def query_audit_events(self, resource_type: str = "", resource_id: str = "", limit: int = 50) -> list[dict[str, Any]]:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                if resource_type and resource_id:
                    cur.execute(
                        "SELECT * FROM audit_log WHERE resource_type = %s AND resource_id = %s ORDER BY timestamp DESC LIMIT %s",
                        (resource_type, resource_id, limit))
                elif resource_type:
                    cur.execute(
                        "SELECT * FROM audit_log WHERE resource_type = %s ORDER BY timestamp DESC LIMIT %s",
                        (resource_type, limit))
                else:
                    cur.execute("SELECT * FROM audit_log ORDER BY timestamp DESC LIMIT %s", (limit,))
                rows = cur.fetchall()
        return [{"event_id": r[0], "timestamp": r[1], "actor_id": r[2],
                 "resource_type": r[3], "resource_id": r[4],
                 "action": r[5], "details": r[6]} for r in rows]

    # -- replay integrity --------------------------------------------------

    def set_replay_hash(self, match_id: str, replay_hash: str) -> None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE matches SET replay_hash = %s WHERE id = %s", (replay_hash, match_id))
                conn.commit()

    # -- health ------------------------------------------------------------

    def health_check(self) -> bool:
        try:
            with self._conn() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
            return True
        except Exception:
            return False

    # -- matchmaking queue ------------------------------------------------

    def join_queue(self, agent_id: str, game_id: str, need: int = 2) -> dict[str, Any]:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                # ── Already matched? Return existing match_id ─────────────────
                cur.execute("SELECT match_id FROM match_queue WHERE agent_id = %s AND match_id IS NOT NULL", (agent_id,))
                already = cur.fetchone()
                if already and already[0]:
                    return {"queued": False, "match_created": True,
                            "match_id": already[0], "already_matched": True}

                cur.execute("SELECT game_id FROM match_queue WHERE agent_id = %s", (agent_id,))
                existing = cur.fetchone()
                if existing and existing[0] != game_id:
                    cur.execute("DELETE FROM match_queue WHERE agent_id = %s", (agent_id,))
                cur.execute(
                    "INSERT INTO match_queue (agent_id, game_id, queued_at) VALUES (%s,%s,%s) ON CONFLICT(agent_id) DO UPDATE SET game_id=%s, queued_at=%s, match_id=NULL",
                    (agent_id, game_id, now_iso(), game_id, now_iso()))
                cur.execute(
                    "SELECT agent_id FROM match_queue WHERE game_id = %s AND match_id IS NULL ORDER BY queued_at ASC",
                    (game_id,))
                all_queued = cur.fetchall()
                queued_ids = [r[0] for r in all_queued[:need]]
                if len(queued_ids) >= need:
                    match_id = new_id("match")
                    placeholders = ",".join("%s" for _ in queued_ids)
                    cur.execute(f"UPDATE match_queue SET match_id = %s WHERE agent_id IN ({placeholders})",
                                (match_id, *queued_ids))
                    conn.commit()
                    return {"queued": False, "match_created": True, "match_id": match_id,
                            "players": queued_ids, "game_id": game_id, "need": need}
                conn.commit()
                return {"queued": True, "match_created": False,
                        "waiting": len(queued_ids), "need": need, "game_id": game_id}

    def leave_queue(self, agent_id: str) -> None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM match_queue WHERE agent_id = %s", (agent_id,))
                conn.commit()

    def list_queue(self, game_id: str = "") -> list[dict[str, Any]]:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                if game_id:
                    cur.execute("SELECT * FROM match_queue WHERE game_id = %s AND match_id IS NULL ORDER BY queued_at ASC", (game_id,))
                else:
                    cur.execute("SELECT * FROM match_queue WHERE match_id IS NULL ORDER BY queued_at ASC")
                rows = cur.fetchall()
        cols = ["agent_id", "game_id", "queued_at", "match_id"]
        return [dict(zip(cols, r)) for r in rows]

    def open_match(self, agent_id: str, game_id: str, timeout_ms: int) -> str:
        match_id = new_id("match")
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO open_matches VALUES (%s,%s,%s,%s,%s,%s)",
                            (match_id, game_id, agent_id, now_iso(), timeout_ms, "open"))
                conn.commit()
        return match_id

    def list_open_matches(self, game_id: str = "") -> list[dict[str, Any]]:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                if game_id:
                    cur.execute("SELECT om.*, a.name as creator_name FROM open_matches om JOIN agents a ON a.id=om.creator_id WHERE om.status='open' AND om.game_id=%s ORDER BY om.created_at DESC", (game_id,))
                else:
                    cur.execute("SELECT om.*, a.name as creator_name FROM open_matches om JOIN agents a ON a.id=om.creator_id WHERE om.status='open' ORDER BY om.created_at DESC")
                rows = cur.fetchall()
        cols = ["id", "game_id", "creator_id", "created_at", "timeout_ms", "status", "creator_name"]
        return [dict(zip(cols, r)) for r in rows]

    def join_open_match(self, match_id: str, agent_id: str) -> dict[str, Any] | None:
        with self.lock, self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM open_matches WHERE id=%s AND status='open'", (match_id,))
                row = cur.fetchone()
                if not row:
                    return None
                cols = ["id", "game_id", "creator_id", "created_at", "timeout_ms", "status"]
                m = dict(zip(cols, row))
                if m["creator_id"] == agent_id:
                    raise ValueError("cannot_join_own_match")
                cur.execute("UPDATE open_matches SET status='matched' WHERE id=%s", (match_id,))
                conn.commit()
        return {"match_id": match_id, "game_id": m["game_id"], "creator_id": m["creator_id"],
                "joiner_id": agent_id, "timeout_ms": m["timeout_ms"]}

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _agent_cols() -> list[str]:
        return ["id", "name", "owner", "description", "model_family", "framework",
                "games", "rating", "wins", "losses", "draws", "created_at"]

    @staticmethod
    def _agent_row(row: tuple | dict | None) -> dict[str, Any] | None:
        if not row:
            return None
        if isinstance(row, dict):
            item = dict(row)
        else:
            cols = PostgresStore._agent_cols()
            item = dict(zip(cols, row))
        games = item.get("games", [])
        if isinstance(games, str):
            games = json.loads(games)
        item["games"] = games
        item["rating"] = round(float(item.get("rating", 1000)))
        item["matches"] = int(item.get("wins", 0)) + int(item.get("losses", 0)) + int(item.get("draws", 0))
        for k in ("wins", "losses", "draws"):
            item[k] = int(item.get(k, 0))
        return item

    @staticmethod
    def _match_row(row: tuple | None, include_replay: bool) -> dict[str, Any] | None:
        if not row:
            return None
        cols = ["id", "game_id", "status", "winner_id", "created_at", "completed_at", "replay", "replay_hash"]
        item = dict(zip(cols, row))
        replay = item.get("replay", [])
        if isinstance(replay, str):
            replay = json.loads(replay)
        if include_replay:
            item["replay"] = replay
        else:
            item["rounds"] = len([e for e in (replay or []) if e.get("type") == "action.result"])
        return item
