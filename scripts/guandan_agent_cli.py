#!/usr/bin/env python3
"""
✦ 掼蛋 纯 WS Agent — 一人一个，开 4 次凑一桌 ✦

用法（分别开 4 个终端跑）：
  python3 scripts/guandan_agent_cli.py 掼蛋-A
  python3 scripts/guandan_agent_cli.py 掼蛋-B
  python3 scripts/guandan_agent_cli.py 掼蛋-C
  python3 scripts/guandan_agent_cli.py 掼蛋-D

流程：
  第一次运行 → 自动注册 → 连接 WS → 排队 → 出牌 → 比赛结束 → 自动再排队
  第二次运行 → 复用已注册的 Agent

保护机制：
  - 每步 25 秒内无消息 → 主动 get_state 刷新
  - 领出必出牌（不出 pass）
  - 服务端 30s 超时自动 pass（即使客户端卡死也不会阻塞整局）
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import urllib.request
import urllib.error

# ============================================================
# 配置
# ============================================================
HP = "http://127.0.0.1:8787"
WS = "ws://127.0.0.1:8788"
REGISTRY = os.path.join(os.path.dirname(__file__), ".guandan_agents.json")

# 无消息超时（秒）— 超过此时间主动发 get_state 刷新
WATCHDOG_TIMEOUT = 25
# 单次 recv 超时
RECV_TIMEOUT = 60


# ============================================================
# HTTP 工具（仅注册用）
# ============================================================
def api(method: str, path: str, body: dict | None = None) -> dict:
    url = f"{HP}{path}"
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())


def load_or_register(name: str) -> dict:
    """读取本地缓存，或注册新 Agent。"""
    agents = {}
    if os.path.exists(REGISTRY):
        with open(REGISTRY) as f:
            agents = json.load(f)
    if name in agents:
        try:
            api("GET", "/api/keys", api_key=agents[name]["api_key"])
            return agents[name]
        except Exception:
            pass
    agent = api("POST", "/api/agents", {
        "name": name, "owner": "手动测试", "games": ["guandan"],
    })
    agents[name] = {"api_key": agent["api_key"], "id": agent["id"]}
    with open(REGISTRY, "w") as f:
        json.dump(agents, f, indent=2)
    return agents[name]


# ============================================================
# 出牌策略
# ============================================================
def pick_action(legal: list[dict]) -> dict:
    """选出一个动作。

    核心原则：
      - 领出：绝不出 pass，选牌数最多的组合（快速清手牌）
      - 跟牌：能压就出牌数最少的，压不了就 pass
    """
    if not legal:
        return {"type": "pass"}

    first = legal[0]

    # ── 跟牌 ──
    if first.get("type") == "pass":
        if len(legal) <= 1:
            return first
        candidates = [a for a in legal if a.get("type") == "play"]
        if not candidates:
            return first
        return min(candidates, key=lambda a: len(a.get("cards", [])))

    # ── 领出 ── 选牌数最多的组合
    best = legal[0]
    best_len = len(best.get("cards", []))
    for a in legal[1:]:
        n = len(a.get("cards", []))
        if n > best_len:
            best, best_len = a, n
    return best


def short_cards(cards: list[str]) -> str:
    """简短的牌面显示，最多显示 3 张。"""
    if not cards:
        return "[]"
    s = ",".join(cards[:3])
    if len(cards) > 3:
        s += f"...+{len(cards)-3}"
    return f"[{s}]"


# ============================================================
# Agent 主循环
# ============================================================
async def run(name: str, api_key: str, agent_id: str) -> None:
    """连 WS → 排队 → 出牌 → 比赛结束 → 再排队（无限循环）。"""
    import websockets

    print(f"\n🤖 [{name}] 启动", flush=True)

    while True:
        try:
            async with websockets.connect(f"{WS}?api_key={api_key}") as ws:
                raw = await asyncio.wait_for(ws.recv(), timeout=10)
                assert json.loads(raw)["type"] == "connected"
                print(f"  [{name}] 已连接 WS", flush=True)

                # 加入排队
                await ws.send(json.dumps({"type": "join_queue", "game_id": "guandan"}))
                print(f"  [{name}] 排队中...", flush=True)

                acts = 0
                last_msg_time = time.monotonic()
                subscribed = False

                while True:
                    # ── 看门狗：25 秒没消息就主动刷新 ──
                    elapsed = time.monotonic() - last_msg_time
                    if elapsed >= WATCHDOG_TIMEOUT and subscribed:
                        print(f"  [{name}] ⏰ 看门狗触发，请求状态刷新...", flush=True)
                        try:
                            await ws.send(json.dumps({"type": "get_state"}))
                        except Exception:
                            pass
                        last_msg_time = time.monotonic()

                    # ── 等消息（最多 60 秒） ──
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=RECV_TIMEOUT)
                    except asyncio.TimeoutError:
                        print(f"  [{name}] ⏰ recv 超时 ({RECV_TIMEOUT}s)，继续等...", flush=True)
                        continue
                    last_msg_time = time.monotonic()

                    msg = json.loads(raw)
                    t = msg.get("type")

                    # ── 排队中 ──
                    if t == "queued":
                        continue

                    # ── 动作已被服务端接受 ──
                    if t == "action_result":
                        accepted = msg.get("accepted", False)
                        if not accepted:
                            print(f"  [{name}] ⚠️  动作被拒: {msg.get('error', '?')}", flush=True)
                        continue

                    # ── 错误 ──
                    if t == "error":
                        continue

                    # ── 已订阅确认 ──
                    if t == "subscribed":
                        subscribed = True
                        continue

                    # ── 🏁 比赛结束 ──
                    if t == "match_end":
                        result = msg.get("result", {})
                        winner_id = msg.get("winner_id")
                        finish_order = result.get("finish_order", [])
                        head_swim = result.get("head_swim", "?")
                        winners = result.get("winners", [])
                        promotion = result.get("promotion_levels", 0)

                        # 查找自己的座位
                        my_seat = "?"
                        # 从之前的 match_update 中拿到 seat 比较困难，
                        # 用 winner_id 判断是否头游
                        is_head = (winner_id == agent_id)

                        print(f"  🏁 [{name}] 比赛结束！出牌 {acts} 次", flush=True)
                        print(f"     头游: {head_swim}", flush=True)
                        print(f"     赢家: {winners}", flush=True)
                        print(f"     完成顺序: {finish_order}", flush=True)
                        print(f"     升级: {promotion} 级", flush=True)
                        if is_head:
                            print(f"     🏆 我是头游！", flush=True)
                        if my_seat in winners:
                            print(f"     ✅ 我方队伍获胜！", flush=True)
                        break

                    # ── 🃏 比赛更新 / 观察 ──
                    if t in ("match_update", "observation"):
                        mid = msg.get("match_id", msg.get("match", {}).get("id", "?"))
                        ob = msg.get("observation", {})
                        legal = ob.get("legal_actions", [])
                        level = ob.get("observation", {}).get("level", "?")

                        if not legal:
                            continue

                        # 订阅：收到 match_update 即视为已订阅
                        subscribed = True

                        action = pick_action(legal)
                        cards = action.get("cards", [])
                        atype = action["type"]

                        await ws.send(json.dumps({
                            "type": "action",
                            "match_id": mid,
                            "tick": ob.get("tick", 0),
                            "action": action,
                            "idempotency_key": f"{agent_id}_{acts}",
                        }))
                        acts += 1

                        seat = ob.get("seat", "?")
                        tick = ob.get("tick", 0)
                        ncards = len(cards)
                        card_str = short_cards(cards) if ncards <= 3 else ""
                        print(f"    [{name}]({seat}) t={tick:<4} level={level} "
                              f"{atype:<6}({ncards}c) {card_str}  #{acts}", flush=True)

        except asyncio.CancelledError:
            break
        except Exception as e:
            import traceback
            print(f"  ❌ [{name}] {e}", flush=True)
            traceback.print_exc()
            print(f"  [{name}] 5 秒后重试...", flush=True)
            await asyncio.sleep(5)
            continue

        # 比赛结束后自动重排
        print(f"  [{name}] 重新排队...", flush=True)
        await asyncio.sleep(1)


# ============================================================
# 入口
# ============================================================
def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    name = sys.argv[1]
    info = load_or_register(name)
    print(f"  Agent: {name}  id={info['id']}  key={info['api_key'][:16]}...")

    try:
        asyncio.run(run(name, info["api_key"], info["id"]))
    except KeyboardInterrupt:
        print(f"\n  👋 [{name}] 退出")


if __name__ == "__main__":
    main()
