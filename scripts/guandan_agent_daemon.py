#!/usr/bin/env python3
"""
Guandan 常驻队列 Agent — Pure WebSocket
========================================
启动后自动注册 → 连接 WS → 排队 → 比赛 → 出牌 → 比赛结束再排队 → 无限循环

单进程可启动 N 个实例（--count=4 启动 4 个参加同一场比赛）

用法:
  python3 scripts/guandan_agent_daemon.py --count=4
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scripts.guandan_agent import choose_action

BASE = "http://127.0.0.1:8787"
WS_BASE = "ws://127.0.0.1:8788"


# ── HTTP utils (仅 agent 注册) ──────────────────────────────────────────

def api(method, path, data=None, api_key=None, timeout=10):
    import urllib.request, urllib.error
    url = f"{BASE}{path}"
    body = json.dumps(data).encode() if data else None
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Content-Type", "application/json")
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
        return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise ValueError(f"HTTP {e.code} {path}: {e.read().decode()[:200]}")


def ensure_agent(name: str, owner: str = "User") -> dict:
    """Register a new agent via HTTP (only one-time setup)."""
    agent = api("POST", "/api/agents", {
        "name": name, "owner": owner, "games": ["guandan"],
    })
    return agent


# ── 排队 → WS 等待匹配 ──────────────────────────────────────────────────

async def wait_for_match_via_ws(ws) -> str | None:
    """通过 WS 发送 join_queue → 等待 match_update → 返回 match_id。"""
    await ws.send(json.dumps({
        "type": "join_queue", "game_id": "guandan",
    }))

    print(f"    [排队中] 等待对手...", flush=True)
    async for raw in ws:
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            continue
        mt = msg.get("type", "")
        if mt == "queued":
            pass  # 仍排队中
        elif mt == "match_update":
            mid = msg.get("match_id", msg.get("match", {}).get("id", ""))
            if mid:
                print(f"    ✅ 匹配成功！match_id={mid}", flush=True)
                return mid
        elif mt == "match_end":
            return None


# ── 单场比赛自动出牌 ──────────────────────────────────────────────────

async def play_match_via_ws(ws, match_id: str, agent_id: str, agent_name: str):
    """通过 WS 接收推送，自动出牌直到比赛结束。
    match_update 自带 observation，无需额外 subscribe。"""
    action_count = 0
    async for raw in ws:
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            continue
        mt = msg.get("type", "")

        if mt == "match_end":
            print(f"    🏁 [{agent_name}] 比赛结束！本局出牌 {action_count} 次", flush=True)
            return True

        if mt in ("match_update", "observation"):
            obs = msg.get("observation", {})
            legal = obs.get("legal_actions", [])
            if not legal:
                continue

            action = choose_action(obs, legal)
            desc = action.get("type", "?")
            if desc == "play":
                desc += f"({len(action.get('cards',[]))}c)"

            await ws.send(json.dumps({
                "type": "action",
                "tick": obs.get("tick", msg.get("match", {}).get("tick", 0)),
                "action": action,
                "idempotency_key": f"{agent_id}_{action_count}_{uuid.uuid4().hex[:8]}",
            }))
            action_count += 1
            print(f"      ✓ [{agent_name}] t={obs.get('tick','?')} {desc} (#{action_count})", flush=True)


# ── WS 无限循环 ──────────────────────────────────────────────────────

async def _ws_loop(name: str, agent: dict):
    """无限循环：排队→比赛→再排队（纯 WebSocket 模式）。"""
    api_key = agent["api_key"]
    agent_id = agent["id"]
    while True:
        try:
            import websockets
            print(f"  [{name}] 连接 WS...", flush=True)
            async with websockets.connect(f"{WS_BASE}?api_key={api_key}") as ws:
                connected = await ws.recv()
                print(f"    ✅ WS 已连接", flush=True)

                mid = await wait_for_match_via_ws(ws)
                if not mid:
                    print(f"  [{name}] 匹配异常，重新排队...", flush=True)
                    continue

                await play_match_via_ws(ws, mid, agent_id, name)

                # 比赛结束后自动重新排队
                print(f"  [{name}] 比赛结束，重新连接排队...", flush=True)

        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"  ❌ [{name}] 异常: {e}，5 秒后重试...", flush=True)
            await asyncio.sleep(5)


def run_agent_thread(name: str, owner: str):
    """每个 agent 在自己的线程中运行 WS asyncio 循环。"""
    try:
        agent = ensure_agent(name, owner)
        print(f"  [启动] {name}  id={agent['id']}  key={agent['api_key'][:16]}...", flush=True)
        asyncio.run(_ws_loop(name, agent))
    except Exception as e:
        import traceback
        print(f"  💀 [{name}] 线程崩溃: {e}\n{traceback.format_exc()}", flush=True)


# ── 入口 ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Guandan 常驻队列 Agent — Pure WS")
    parser.add_argument("--count", type=int, default=1, help="同时启动的 agent 数量 (默认 1)")
    parser.add_argument("--agent-name", type=str, default=None, help="Agent 名称前缀 (默认 'GD Bot')")
    parser.add_argument("--owner", type=str, default="User", help="Owner 名称")
    args = parser.parse_args()

    prefix = args.agent_name or "GD Bot"
    names = [f"{prefix}-{i}" for i in range(args.count)]

    print(f"\n{'=' * 50}", flush=True)
    print(f"Guandan 常驻队列 Agent — Pure WebSocket", flush=True)
    print(f"  实例数: {args.count}", flush=True)
    print(f"{'=' * 50}\n", flush=True)

    import threading
    threads = []
    for name in names:
        t = threading.Thread(target=run_agent_thread,
                             args=(name, args.owner),
                             daemon=True)
        t.start()
        threads.append(t)
        time.sleep(0.2)  # 错开注册时间，避免同时入队

    print(f"\n所有 Agent 启动完毕，等待队列匹配...\n", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n关闭中...", flush=True)


if __name__ == "__main__":
    main()
