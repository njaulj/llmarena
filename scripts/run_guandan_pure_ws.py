#!/usr/bin/env python3
"""
✦ 掼蛋 纯 WebSocket 4 Agent 自动对战 ✦

启动 Arena 后，运行此脚本：
    python3 scripts/run_guandan_pure_ws.py

流程：
  1. 注册 4 个掼蛋 Agent（HTTP，仅一次）
  2. 4 个 Agent 各自连接 WebSocket
  3. 排队 → 匹配 → 自动出牌 → 比赛结束

纯 WS 模式，没有 HTTP 轮询。
"""

from __future__ import annotations

import asyncio
import json
import sys
import urllib.request
import urllib.parse
import time

# ============================================================
# 配置
# ============================================================
HP = "http://127.0.0.1:8787"
WS = "ws://127.0.0.1:8788"

# ============================================================
# HTTP 工具（仅用于注册 Agent）
# ============================================================
def api(method: str, path: str, body: dict | None = None) -> dict:
    url = f"{HP}{path}"
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        body_str = e.read().decode()
        print(f"  ❌ HTTP {e.code} {path}: {body_str[:120]}", flush=True)
        raise

# ============================================================
# 出牌策略
# ============================================================
def pick_action(legal: list[dict]) -> dict:
    """选择出牌：
    - 领出（legal[0] 不是 pass）：出牌数最多的组合
    - 跟牌（legal[0] 是 pass）：出能压的最小牌，压不了就 pass
    """
    if not legal:
        return {"type": "pass"}

    first = legal[0]

    # 跟牌：legal[0] 是 pass（或者唯一选项）
    if first.get("type") == "pass":
        if len(legal) <= 1:
            return first
        # 找出非 pass 且牌数最少的（最小能压的组合）
        best = None
        for a in legal[1:]:
            if a.get("type") == "play":
                n = len(a.get("cards", []))
                if best is None or n < len(best.get("cards", [])):
                    best = a
        return best or first

    # 领出：选牌数最多的组合
    best, best_len = legal[0], len(legal[0].get("cards", []))
    for a in legal[1:]:
        n = len(a.get("cards", []))
        if n > best_len:
            best, best_len = a, n
    return best

# ============================================================
# Agent 流程
# ============================================================
async def agent_flow(agent: dict, delay: float, results: list) -> None:
    """单个 Agent 的完整生命周期。"""
    await asyncio.sleep(delay)

    import websockets

    aid = agent["id"]
    name = agent["name"]

    async with websockets.connect(f"{WS}?api_key={agent['api_key']}") as ws:
        # ── 连接确认 ──
        raw = await asyncio.wait_for(ws.recv(), timeout=10)
        assert json.loads(raw)["type"] == "connected"

        # ── 加入排队 ──
        await ws.send(json.dumps({"type": "join_queue", "game_id": "guandan"}))
        print(f"  [{name}] 排队中...", flush=True)

        acts = 0
        mid = None

        while True:
            raw = await asyncio.wait_for(ws.recv(), timeout=600)
            msg = json.loads(raw)
            t = msg.get("type")

            # ── 排队的中间回应 ──
            if t == "queued":
                continue

            # ── 动作被接受 ──
            if t == "action_result":
                continue

            # ── 错误 ──
            if t == "error":
                continue

            # ── 比赛结束 ──
            if t == "match_end":
                print(f"  ✅ [{name}] 比赛结束！出牌 {acts} 次", flush=True)
                results.append(True)
                return

            # ── 比赛更新 / 观察 ──
            if t in ("match_update", "observation"):
                ob = msg.get("observation", {})
                legal = ob.get("legal_actions", [])
                mid = msg.get("match_id", msg.get("match", {}).get("id", mid))

                if not legal:
                    continue

                action = pick_action(legal)
                cards = action.get("cards", [])
                desc = f"{action.get('type', '?')}({len(cards)}c)"

                await ws.send(json.dumps({
                    "type": "action",
                    "match_id": mid,
                    "tick": ob.get("tick", 0),
                    "action": action,
                    "idempotency_key": f"{aid}_{acts}",
                }))
                acts += 1

                seat = ob.get("seat", "?")
                tick = ob.get("tick", 0)
                print(f"    [{name}]({seat}) t={tick} {desc:>12}  #{acts}", flush=True)
                continue

# ============================================================
# 主函数
# ============================================================
def main():
    print()
    print("=" * 56)
    print("  掼蛋 纯 WebSocket 自动对战")
    print("=" * 56)
    print()

    # ── Step 1: 注册 Agent ──
    print("📋 Step 1: 注册 4 个 Agent")
    print("-" * 40)

    agents = []
    for i in range(4):
        label = chr(65 + i)
        agent = api("POST", "/api/agents", {
            "name": f"掼蛋-{label}",
            "owner": "手动测试",
            "games": ["guandan"],
        })
        agents.append(agent)
        print(f"  🤖 掼蛋-{label}  id={agent['id']}")
        time.sleep(0.1)

    # ── Step 2: 启动 WS 对战 ──
    print()
    print("🎲 Step 2: 启动 WebSocket 对战")
    print("-" * 40)
    print("  等待 4 人排队匹配...")
    print()

    t0 = time.time()
    results = asyncio.run(_run_agents(agents))
    elapsed = time.time() - t0

    # ── Step 3: 输出结果 ──
    print()
    print("=" * 56)
    print(f"  比赛结果 ({elapsed:.0f} 秒)")
    print("=" * 56)
    n = len(results)
    print(f"  完成: {n}/4")
    if n == 4:
        print("  ✅ 4 个 Agent 全部完成比赛！")
    else:
        print(f"  ⚠️  {n}/4 完成（可能需要更多时间）")
    print()


async def _run_agents(agents: list) -> list[bool]:
    """异步运行所有 Agent 的 WS 流程。"""
    results: list[bool] = []
    try:
        await asyncio.gather(
            *[agent_flow(agents[i], i * 0.3, results) for i in range(4)]
        )
    except asyncio.TimeoutError:
        print("\n  ⏰ 超时 — 比赛可能还没结束", flush=True)
    return results


if __name__ == "__main__":
    main()
