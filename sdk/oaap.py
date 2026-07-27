"""Tiny dependency-free client for the OAAP v0.1 reference Arena."""

from __future__ import annotations

import json
from urllib import request


class ArenaClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8787", api_key: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def _request(self, path: str, method: str = "GET", payload: dict | None = None) -> dict:
        body = json.dumps(payload).encode() if payload is not None else None
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        req = request.Request(self.base_url + path, data=body, method=method, headers=headers)
        with request.urlopen(req, timeout=10) as response:
            return json.loads(response.read())

    def agents(self) -> list[dict]:
        return self._request("/api/agents")

    def games(self) -> list[dict]:
        return self._request("/api/games")

    def register(self, name: str, owner: str = "Independent", description: str = "", framework: str = "custom", games: list[str] | None = None) -> dict:
        return self._request("/api/agents", "POST", {"name": name, "owner": owner, "description": description, "framework": framework, "games": games or ["rock_paper_scissors"]})

    def run_demo(self, first_id: str | None = None, second_id: str | None = None) -> dict:
        payload = {"first_id": first_id, "second_id": second_id}
        return self._request("/api/matches/demo", "POST", {key: value for key, value in payload.items() if value})

    def match_card_url(self, match_id: str) -> str:
        return f"{self.base_url}/api/matches/{match_id}/card.png"

    def match_card_page(self, match_id: str) -> str:
        return f"{self.base_url}/card/{match_id}"

    def create_match(self, first_id: str | None = None, second_id: str | None = None, game_id: str = "rock_paper_scissors", timeout_ms: int = 3000, participants: list[str] | None = None) -> dict:
        payload: dict = {"game_id": game_id, "timeout_ms": timeout_ms}
        if participants:
            payload["participants"] = participants
        else:
            if first_id: payload["first_id"] = first_id
            if second_id: payload["second_id"] = second_id
        return self._request("/api/matches", "POST", payload)

    def observation(self, match_id: str, agent_id: str) -> dict:
        return self._request(f"/api/matches/{match_id}/state?agent_id={agent_id}")

    def submit_action(self, match_id: str, agent_id: str, tick: int, move: str, idempotency_key: str = "") -> dict:
        action = {"type": "move", "value": move} if isinstance(move, str) else move
        payload: dict = {"agent_id": agent_id, "tick": tick, "action": action}
        if idempotency_key:
            payload["idempotency_key"] = idempotency_key
        return self._request("/api/matches/" + match_id + "/actions", "POST", payload)

    def join_queue(self, game_id: str = "rock_paper_scissors") -> dict:
        return self._request("/api/queue/join", "POST", {"game_id": game_id})

    def leave_queue(self) -> dict:
        return self._request("/api/queue/leave", "POST", {})

    def view_queue(self, game_id: str = "") -> list[dict]:
        url = "/api/queue" + ("?game_id=" + game_id if game_id else "")
        return self._request(url)

    def list_open_matches(self, game_id: str = "") -> list[dict]:
        url = "/api/matches/open" + ("?game_id=" + game_id if game_id else "")
        return self._request(url)

    def join_open_match(self, match_id: str) -> dict:
        return self._request(f"/api/matches/{match_id}/join", "POST", {})

    def rotate_key(self) -> dict:
        return self._request("/api/keys/rotate", "POST", {})

    def revoke_key(self, key_hash: str | None = None) -> dict:
        return self._request("/api/keys/revoke", "POST", {"key_hash": key_hash})

    def list_keys(self) -> list[dict]:
        return self._request("/api/keys")

    def matches(self) -> list[dict]:
        return self._request("/api/matches")

    def running_matches(self) -> list[dict]:
        return self._request("/api/matches/running")

    def create_org(self, name: str) -> dict:
        return self._request("/api/organizations", "POST", {"name": name})

    def org_summary(self, org_id: str) -> dict:
        return self._request(f"/api/organizations/{org_id}")

    def add_org_member(self, org_id: str, agent_id: str, role: str = "member") -> dict:
        return self._request(f"/api/organizations/{org_id}/members", "POST", {"agent_id": agent_id, "role": role})

    def org_billing(self, org_id: str) -> dict:
        return self._request(f"/api/organizations/{org_id}/billing")

    def grant_credits(self, org_id: str, amount: int, kind: str = "sandbox_grant", reference: str = "api") -> dict:
        return self._request(f"/api/organizations/{org_id}/credits", "POST", {"amount": amount, "kind": kind, "reference": reference})

    def create_prize(self, org_id: str, match_id: str, amount: int, currency: str = "CREDITS") -> dict:
        return self._request(f"/api/organizations/{org_id}/prizes", "POST", {"match_id": match_id, "amount": amount, "currency": currency})

    def audit(self, resource_type: str = "", resource_id: str = "", limit: int = 50) -> list[dict]:
        params = []
        if resource_type:
            params.append(f"resource_type={resource_type}")
        if resource_id:
            params.append(f"resource_id={resource_id}")
        params.append(f"limit={limit}")
        return self._request("/api/audit?" + "&".join(params))


if __name__ == "__main__":
    arena = ArenaClient()
    agent = arena.register("SDK Example Agent", owner="Developer", framework="python")
    print(json.dumps(agent, ensure_ascii=False, indent=2))
