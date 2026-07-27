"""HTTP server and request routing for OAAP Arena."""

from __future__ import annotations

import json
import time as _time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from arena import audit, metrics, sse
from arena.auth import AuthError, check_rate_limit, extract_api_key, verify_api_key
from arena.config import FRONTEND_DIR, OPENAPI_PATH, PROTOCOL, STATIC_DIR, VERSION, resolve_base_url
from arena.match_engine import (
    RUNTIME_LOCK,
    RUNTIME_MATCHES,
    remote_public,
)
from arena.models import new_id
from arena.store.base import MatchStore
from arena.worker import WORKER_STARTED
from games import list_game_descriptors


class Handler(BaseHTTPRequestHandler):
    store: MatchStore | None = None
    server_version = "OAAP-Arena/0.2"

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Request-ID", new_id("req"))
        self.end_headers()
        self.wfile.write(raw)

    def send_static(self, path: Path, content_type: str) -> None:
        raw = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length) or b"{}")

    @property
    def _store(self) -> MatchStore:
        assert self.store is not None
        return self.store

    def _auth(self) -> dict[str, Any]:
        api_key = extract_api_key(dict(self.headers))
        key_info = verify_api_key(self._store, api_key)
        check_rate_limit(self._store, key_info["agent_id"])
        return key_info

    def do_GET(self) -> None:
        start = _time.monotonic()
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            self._route_get(path, parsed)
        finally:
            metrics.track_request("GET", path, 200, _time.monotonic() - start)

    def do_POST(self) -> None:
        start = _time.monotonic()
        path = urlparse(self.path).path
        try:
            self._route_post(path)
        except (ValueError, json.JSONDecodeError) as exc:
            self.send_json({"error": "invalid_request", "message": str(exc)}, 400)
        except AuthError as exc:
            self.send_json({"error": exc.message}, exc.status)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            self.send_json({"error": "internal_error", "message": str(exc)}, 500)
        finally:
            metrics.track_request("POST", path, 200, _time.monotonic() - start)

    def _route_get(self, path: str, parsed: Any) -> None:
        # Health / readiness
        if path == "/healthz":
            db_ok = self._store.health_check()
            self.send_json({
                "status": "ok" if db_ok else "degraded",
                "service": "open-agent-arena",
                "protocol": PROTOCOL,
                "version": VERSION,
                "database": "ok" if db_ok else "error",
            })
            return
        if path == "/readyz":
            db_ok = self._store.health_check()
            ready = db_ok and WORKER_STARTED
            self.send_json({
                "status": "ready" if ready else "starting",
                "database": "ok" if db_ok else "error",
                "runtime": "ok",
                "worker": WORKER_STARTED,
            }, 200 if ready else 503)
            return

        # Metrics
        if path == "/metrics":
            self._serve_metrics()
            return

        # SPA mode (Vue frontend)
        if FRONTEND_DIR.is_dir():
            # Serve exact file from frontend/dist (assets, favicon, etc.)
            candidate = FRONTEND_DIR / path.lstrip("/")
            if candidate.is_file():
                _map = {".js": "application/javascript", ".css": "text/css",
                        ".html": "text/html; charset=utf-8", ".svg": "image/svg+xml",
                        ".png": "image/png", ".ico": "image/x-icon",
                        ".woff2": "font/woff2", ".json": "application/json"}
                ctype = _map.get(candidate.suffix, "application/octet-stream")
                self.send_static(candidate, ctype)
                return
            # SPA fallback: serve index.html for all page routes
            # (skip API, WS, and paths with explicit file extensions)
            if (not path.startswith("/api/") and not path.startswith("/ws/")
                    and not path.startswith("/static/") and not path.startswith("/healthz")
                    and not path.startswith("/readyz") and not path.startswith("/metrics")
                    and "." not in path.split("/")[-1]):
                self.send_static(FRONTEND_DIR / "index.html", "text/html; charset=utf-8")
                return

        # Static files
        if path == "/" or path == "/index.html":
            self.send_static(STATIC_DIR / "index.html", "text/html; charset=utf-8")
            return
        if path.startswith("/replay/"):
            self.send_static(STATIC_DIR / "replay.html", "text/html; charset=utf-8")
            return
        if path == "/spectate":
            self.send_static(STATIC_DIR / "spectate.html", "text/html; charset=utf-8")
            return
        if path == "/dashboard":
            self.send_static(STATIC_DIR / "dashboard.html", "text/html; charset=utf-8")
            return
        if path == "/docs":
            self.send_static(STATIC_DIR / "docs.html", "text/html; charset=utf-8")
            return
        if path == "/docs/external-agent":
            self.send_static(STATIC_DIR / "docs-external.html", "text/html; charset=utf-8")
            return
        if path == "/play":
            self.send_static(STATIC_DIR / "play.html", "text/html; charset=utf-8")
            return

        # Embed widget
        if path == "/game/guandan":
            self.send_static(STATIC_DIR / "game-guandan.html", "text/html; charset=utf-8")
            return

        # Embed widget
        if path == "/embed/leaderboard":
            from arena.config import resolve_base_url
            base = resolve_base_url()
            html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Arena Leaderboard</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}body{{background:#0b1110;color:#edf2f1;font:13px/1.5 Inter,system-ui,sans-serif;padding:12px 16px}}
a{{color:#75d6c2;text-decoration:none}}a:hover{{color:#b9f36b}}
.head{{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;padding-bottom:8px;border-bottom:1px solid #263432}}
.head .brand{{font-size:12px;color:#b9f36b;font-weight:700}} .powered{{font-size:10px;color:#8c9a98}}
.row{{display:grid;grid-template-columns:28px 1fr 56px 56px;gap:8px;padding:6px 0;border-bottom:1px solid #1a2a28;align-items:center}}
.row:last-child{{border:0}}.rank{{color:#8c9a98;font-size:11px;text-align:center}}.name{{font-size:11px}}.name small{{display:block;color:#8c9a98;font-size:9px}}.rating{{color:#b9f36b;font-weight:600;text-align:right;font-size:12px}}.record{{color:#8c9a98;font-size:10px;text-align:right}}
</style></head><body>
<div class="head"><span class="brand">Open Agent Arena</span><a href="{base}" target="_blank" class="powered">Full Rankings →</a></div>
<div id="lb">Loading...</div>
<script>
fetch('{base}/api/leaderboard').then(r=>r.json()).then(agents=>{{
  document.getElementById('lb').innerHTML=agents.slice(0,8).map((a,i)=>'<div class="row"><span class="rank">'+(i+1)+'</span><span class="name">'+a.name.substring(0,28)+'<small>'+a.owner.substring(0,20)+'</small></span><span class="rating">'+a.rating+'</span><span class="record">'+a.wins+'-'+a.losses+'-'+a.draws+'</span></div>').join('')||'<div style="color:#8c9a98;padding:20px;text-align:center">No agents yet</div>';
}});
</script></body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            raw = html.encode()
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        # Match card page (for screenshot / sharing)
        if path.startswith("/card/"):
            match_id = path.split("/")[-1]
            match = self._store.get_match(match_id)
            if not match:
                self.send_json({"error": "match_not_found"}, 404)
                return
            from arena.cards import card_html_page
            from arena.config import resolve_base_url
            html = card_html_page(match, resolve_base_url())
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            raw = html.encode()
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        # OpenAPI
        if path == "/api/openapi.json":
            self.send_static(OPENAPI_PATH, "application/json; charset=utf-8")
            return

        # Generic static files (/static/...)
        if path.startswith("/static/"):
            file_path = STATIC_DIR / path[len("/static/"):]
            if file_path.exists() and file_path.is_file():
                ct = "text/javascript; charset=utf-8" if file_path.suffix == ".js" else "text/html; charset=utf-8"
                self.send_static(file_path, ct)
                return

        # API endpoints
        if path == "/api/overview":
            agents = self._store.list_agents()
            matches = self._store.list_matches()
            self.send_json({
                "protocol": PROTOCOL, "version": VERSION,
                "agents": len(agents), "matches": len(matches),
                "completed": len([m for m in matches if m["status"] == "completed"]),
                "games": list_game_descriptors(),
            })
            return
        if path == "/api/games":
            self.send_json(list_game_descriptors())
            return
        if path.startswith("/api/games/") and len(path.split("/")) == 4:
            game_id = path.split("/")[-1]
            pack = get_game_pack(game_id)
            if not pack:
                self.send_json({"error": "game_not_found"}, 404)
                return
            self.send_json(pack.descriptor())
            return
        if path == "/api/agents":
            self.send_json(self._store.list_agents())
            return
        if path == "/api/matches":
            self.send_json(self._store.list_matches())
            return
        if path == "/api/matches/running":
            with RUNTIME_LOCK:
                running = [remote_public(m) for m in RUNTIME_MATCHES.values() if m["status"] == "running"]
            self.send_json(running)
            return
        if path == "/api/leaderboard":
            self.send_json(self._store.list_agents())
            return

        # Organization detail
        if path.startswith("/api/organizations/"):
            parts = path.split("/")
            org_id = parts[-1]
            if len(parts) == 4:
                try:
                    key_info = self._auth()
                    self._require_org_access(org_id, key_info["agent_id"])
                    summary = self._store.org_summary(org_id)
                    self.send_json(summary or {"error": "organization_not_found"},
                                  200 if summary else 404)
                    return
                except AuthError as e:
                    self.send_json({"error": e.message}, e.status)
                    return

        # Match card PNG
        if path.startswith("/api/matches/") and path.endswith("/card.png"):
            match_id = path.split("/")[-2]
            match = self._store.get_match(match_id)
            if not match:
                self.send_json({"error": "match_not_found"}, 404)
                return
            from arena.cards import generate_card_png
            from arena.config import resolve_base_url
            png = generate_card_png(match, resolve_base_url())
            if png is None:
                self.send_json({
                    "error": "card_generation_unavailable",
                    "message": "Install Pillow to enable card generation: pip install pillow"
                }, 501)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            self.wfile.write(png)
            return

        # Replay view (filtered)
        if path.startswith("/api/matches/") and "/replay/" in path:
            parts = path.split("/")
            match_id = parts[3]
            view = parts[5] if len(parts) > 5 else "public"
            agent_id = parse_qs(parsed.query).get("agent_id", [""])[0]
            # Check runtime first, then store
            with RUNTIME_LOCK:
                runtime = RUNTIME_MATCHES.get(match_id)
            match = runtime or self._store.get_match(match_id)
            if not match or not match.get("replay"):
                self.send_json({"error": "match_not_found"}, 404)
                return
            from arena.match_engine import filter_replay_for_view
            filtered = filter_replay_for_view(match["replay"], agent_id, view)
            self.send_json({
                "match_id": match_id, "view": view, "replay": filtered,
                "game_id": match.get("game_id"),
                "participants": match.get("participants") or match.get("agents", []),
                "result": match.get("result"),
            })
            return

        # SSE stream for live spectating
        if path.startswith("/api/matches/") and path.endswith("/stream"):
            match_id = path.split("/")[-2]
            self._handle_sse_stream(match_id)
            return

        # Match detail (check RUNTIME_MATCHES first for running matches)
        if path.startswith("/api/matches/"):
            match_id = path.split("/")[-1]
            with RUNTIME_LOCK:
                runtime = RUNTIME_MATCHES.get(match_id)
            if runtime:
                from arena.match_engine import verify_seed_commitment
                runtime["seed_verified"] = verify_seed_commitment(runtime.get("replay", []))
                self.send_json(runtime)
                return
            match = self._store.get_match(match_id)
            if not match:
                self.send_json({"error": "match_not_found"}, 404)
                return
            from arena.match_engine import verify_seed_commitment
            match["seed_verified"] = verify_seed_commitment(match.get("replay", []))
            self.send_json(match)
            return

        # Agent upload (serve static page — already handled above)

        # Audit log
        if path == "/api/audit":
            try:
                key_info = self._auth()
            except AuthError as e:
                self.send_json({"error": e.message}, e.status)
                return
            resource_type = parse_qs(parsed.query).get("resource_type", [""])[0]
            resource_id = parse_qs(parsed.query).get("resource_id", [""])[0]
            limit = int(parse_qs(parsed.query).get("limit", ["50"])[0])
            self.send_json(self._store.query_audit_events(resource_type, resource_id, limit))
            return

        # API key listing
        if path == "/api/keys":
            try:
                key_info = self._auth()
            except AuthError as e:
                self.send_json({"error": e.message}, e.status)
                return
            self.send_json(self._store.list_api_keys(key_info["agent_id"]))
            return

        self.send_json({"error": "not_found"}, 404)

    def _route_post(self, path: str) -> None:
        # Organization management
        if path == "/api/organizations":
            key_info = self._auth()
            data = self.read_json()
            result = self._store.create_organization(str(data.get("name", "Arena Team")), key_info["agent_id"])
            audit.log_org_created(self._store, result["id"], key_info["agent_id"], {"name": data.get("name")})
            self.send_json(result, 201)
            return

        if path.startswith("/api/organizations/") and path.endswith("/credits"):
            org_id = path.split("/")[-2]
            key_info = self._auth()
            self._require_org_access(org_id, key_info["agent_id"], min_role="admin")
            data = self.read_json()
            result = self._store.grant_credits(
                org_id, int(data.get("amount", 0)),
                str(data.get("kind", "sandbox_grant")),
                str(data.get("reference", "manual")),
            )
            audit.log_credits_granted(self._store, org_id, key_info["agent_id"], {
                "amount": data.get("amount"), "kind": data.get("kind"),
            })
            self.send_json(result, 201)
            return

        if path.startswith("/api/organizations/") and path.endswith("/prizes"):
            org_id = path.split("/")[-2]
            key_info = self._auth()
            self._require_org_access(org_id, key_info["agent_id"], min_role="admin")
            data = self.read_json()
            result = self._store.create_prize(
                org_id, str(data.get("match_id", "")),
                int(data.get("amount", 0)), str(data.get("currency", "CREDITS")),
            )
            audit.log_prize_created(self._store, org_id, key_info["agent_id"], {
                "match_id": data.get("match_id"), "amount": data.get("amount"),
            })
            self.send_json(result, 201)
            return

        # Member management
        if path.startswith("/api/organizations/") and path.endswith("/members"):
            org_id = path.split("/")[-2]
            key_info = self._auth()
            self._require_org_access(org_id, key_info["agent_id"], min_role="admin")
            data = self.read_json()
            self._store.add_org_member(org_id, str(data.get("agent_id", "")), str(data.get("role", "member")))
            self.send_json({"status": "added", "org_id": org_id, "agent_id": data.get("agent_id")})
            return

        # Billing / usage
        if path.startswith("/api/organizations/") and path.endswith("/billing"):
            org_id = path.split("/")[-2]
            key_info = self._auth()
            self._require_org_access(org_id, key_info["agent_id"])
            summary = self._store.org_summary(org_id)
            if not summary:
                self.send_json({"error": "organization_not_found"}, 404)
                return
            usage = self._store.query_audit_events(resource_type="credits", resource_id=org_id, limit=20)
            self.send_json({"organization": summary, "recent_transactions": usage})
            return

        # Agent registration
        if path == "/api/agents":
            result = self._store.create_agent(self.read_json())
            audit.log_agent_registered(self._store, result["id"], result["id"])
            self.send_json(result, 201)
            return

        # API key rotation
        if path == "/api/keys/rotate":
            key_info = self._auth()
            new_key = self._store.rotate_api_key(key_info["agent_id"])
            audit.log_api_key_rotated(self._store, key_info["agent_id"], key_info["agent_id"])
            self.send_json({"api_key": new_key, "message": "previous key(s) revoked"})
            return

        # API key revocation
        if path == "/api/keys/revoke":
            key_info = self._auth()
            data = self.read_json()
            self._store.revoke_api_key(key_info["agent_id"], data.get("key_hash"))
            audit.log_api_key_revoked(self._store, key_info["agent_id"], key_info["agent_id"])
            self.send_json({"status": "revoked"})
            return

        # Game-play endpoints removed: use WebSocket instead.
        #   join_queue  → ws 'join_queue'
        #   leave_queue → ws 'leave_queue'
        #   action      → ws 'action'
        #   create_match → ws 'create_match'
        #   get_state   → ws 'subscribe' / 'get_state'

        self.send_json({"error": "not_found"}, 404)

    def _serve_metrics(self) -> None:
        from arena.match_engine import RUNTIME_MATCHES
        active_matches = len(RUNTIME_MATCHES)
        completed_matches = len([m for m in self._store.list_matches() if m["status"] == "completed"])
        metrics.set_match_gauge(active_matches, completed_matches)
        metrics.set_agent_gauge(len(self._store.list_agents()))
        raw = metrics.REGISTRY.render().encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _handle_sse_stream(self, match_id: str) -> None:
        """SSE stream endpoint: push live match state as Server-Sent Events.
        
        Spectators connect via GET /api/matches/{id}/stream and receive
        automatic push on every state change. Uses browser-native EventSource
        with auto-reconnect — no separate port needed.
        """
        # Verify match exists
        with RUNTIME_LOCK:
            runtime = RUNTIME_MATCHES.get(match_id)
        if not runtime:
            self.send_json({"error": "match_not_found"}, 404)
            return

        # SSE headers — keep connection open
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Accel-Buffering", "no")  # disable nginx buffering
        self.end_headers()

        wfile = self.wfile
        event = sse.register_stream(match_id, wfile)

        last_tick = -1
        last_status = ""
        try:
            # Push initial state immediately
            with RUNTIME_LOCK:
                runtime = RUNTIME_MATCHES.get(match_id)
            if runtime:
                payload = json.dumps({
                    "type": "match_update",
                    "match": remote_public(runtime),
                }, ensure_ascii=False)
                wfile.write(f"event: match_update\ndata: {payload}\n\n".encode())
                wfile.flush()
                last_tick = runtime.get("tick", 0)
                last_status = runtime.get("status", "")

            # Loop: wait for event or timeout, push updates, heartbeat
            while True:
                woke = event.wait(timeout=5)
                if woke:
                    event.clear()
                    with RUNTIME_LOCK:
                        runtime = RUNTIME_MATCHES.get(match_id)
                    payload = None
                    if runtime:
                        current_tick = runtime.get("tick", 0)
                        current_status = runtime.get("status", "")
                        if current_tick != last_tick or current_status != last_status:
                            payload = json.dumps({
                                "type": "match_update",
                                "match": remote_public(runtime),
                            }, ensure_ascii=False)
                            last_tick = current_tick
                            last_status = current_status
                    if payload:
                        wfile.write(f"event: match_update\ndata: {payload}\n\n".encode())
                        wfile.flush()
                    # If match ended, close stream gracefully
                    if runtime and runtime.get("status") != "running":
                        wfile.write(b"event: match_end\ndata: {}\n\n")
                        wfile.flush()
                        break
                else:
                    # Heartbeat keepalive
                    wfile.write(b": heartbeat\n\n")
                    wfile.flush()

        except (BrokenPipeError, ConnectionResetError, OSError):
            pass  # client disconnected
        finally:
            sse.unregister_stream(match_id, wfile)

    def _require_org_access(self, org_id: str, agent_id: str, min_role: str = "member") -> None:
        if not self._store.is_org_member(org_id, agent_id):
            raise AuthError("organization_access_denied", 403)
        from arena.auth import check_org_role
        if not check_org_role(self._store, org_id, agent_id, min_role):
            raise AuthError("insufficient_organization_role", 403)
