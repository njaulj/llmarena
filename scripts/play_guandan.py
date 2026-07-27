#!/usr/bin/env python3
"""✦ 掼蛋 (Guandan) 完整自动对战 ✦

启动 Arena → 注册 4 个 Agent → 创建掼蛋比赛 → 自动打完整局 → 输出可观测结果

用法:
  python scripts/play_guandan.py

启动后打开:
  🎮 观战:  http://127.0.0.1:8787/spectate
  🃏 成绩卡: http://127.0.0.1:8787/card/{match_id}
  📜 回放:  http://127.0.0.1:8787/api/matches/{match_id}
"""

from __future__ import annotations

import json
import os
import sys
import time
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from arena.config import ARENA_HOST, ARENA_PORT
from arena.match_engine import RUNTIME_LOCK, RUNTIME_MATCHES, create_remote_match, submit_remote_action, remote_public
from arena.server import Handler
from arena.store import create_store
from arena.worker import start_worker


# ═══════════════════════════════════════════════════════════════════════
# Step 0: 启动服务器
# ═══════════════════════════════════════════════════════════════════════

store = create_store()
Handler.store = store

with RUNTIME_LOCK:
    for runtime in store.load_active_runtimes():
        RUNTIME_MATCHES[runtime["id"]] = runtime

start_worker(store)

server = ThreadingHTTPServer((ARENA_HOST, ARENA_PORT), Handler)
import threading
server_thread = threading.Thread(target=server.serve_forever, daemon=True)
server_thread.start()

BASE = f"http://{ARENA_HOST}:{ARENA_PORT}"
print(f"\n🧩 Arena 服务器 → {BASE}")
print()

# ═══════════════════════════════════════════════════════════════════════
# Step 1: 注册 4 个掼蛋 Agent
# ═══════════════════════════════════════════════════════════════════════

agent_names = ["Alpha-A", "Beta-B", "Gamma-C", "Delta-D"]
agents = []
for n in agent_names:
    agent = store.create_agent({
        "name": f"掼蛋-{n}",
        "owner": "Arena",
        "games": ["guandan"],
    })
    agents.append(agent)
    print(f"  🤖 {agent['name']:12s}  id={agent['id']}")

print()

# ═══════════════════════════════════════════════════════════════════════
# Step 2: 创建掼蛋比赛（4人局）
# ═══════════════════════════════════════════════════════════════════════

participants = [a for a in agents]  # use full dict for seat assignment
match = create_remote_match(participants, "guandan", 300000, store)
match_id = match["id"]

print(f"🎮 掼蛋比赛已创建！")
print(f"    ID:      {match_id}")
print(f"    玩家:    {', '.join(a['name'] for a in agents)}")
print(f"    🔗 成绩卡:  {BASE}/card/{match_id}")
print(f"    🔗 比赛详情: {BASE}/api/matches/{match_id}")
print()

# ═══════════════════════════════════════════════════════════════════════
# Step 3: 自动对战
# ═══════════════════════════════════════════════════════════════════════

from arena.guandan_engine import GuandanEngine, classify, hand_can_beat, _ht_from_dict  # noqa: E402


def auto_play(hand: list[str], trick: dict, level: str) -> dict | None:
    """自动出牌决策。
    
    策略:
      领出 → 最小单张
      压牌 → 如果能压则出最小能压的，否则 Pass
    """
    if not hand:
        return None

    to_beat = _ht_from_dict(trick.get("hand_type"))

    if to_beat is None:
        # 领出：最小单张（hand 已升序排序，hand[0] 最小）
        return {"type": "play", "cards": [hand[0]]}

    # 压牌
    for c in hand:
        c_ht = classify([c], level)
        if c_ht and c_ht.can_beat(to_beat, level):
            return {"type": "play", "cards": [c]}

    return {"type": "pass"}


with RUNTIME_LOCK:
    rm = RUNTIME_MATCHES[match_id]

engine = GuandanEngine()
tick = 1
action_count = 0
MAX_ACTIONS = 600
log_lines = []

print("🎲 比赛开始...")
print("─" * 50)

while action_count < MAX_ACTIONS:
    state = rm["state"]
    seat = state["current_seat"]
    hand = state["hands"].get(seat, [])
    trick = state["current_trick"]
    finished = state["finished"]

    # 找 agent_id
    agent_id = None
    for p in rm["participants"]:
        if p["seat"] == seat:
            agent_id = p["id"]
            break
    if not agent_id:
        break

    # 已出完的跳过
    if seat in finished:
        try:
            submit_remote_action(store, match_id, agent_id, tick, {"type": "pass"})
            tick += 1
            action_count += 1
            continue
        except ValueError:
            break

    action = auto_play(hand, trick, state["level"])
    if action is None:
        break

    try:
        result = submit_remote_action(store, match_id, agent_id, tick, action)
        tick += 1
        action_count += 1

        # 日志
        if action["type"] == "pass":
            log_lines.append(f"  ⏭️  [{seat}] Pass")
        else:
            cards = ", ".join(action["cards"])
            log_lines.append(f"  🃏  [{seat}] {cards}  (手牌 {len(hand)-1} 张)")

        # 检查结束
        if engine.is_terminal(state):
            break

    except ValueError as e:
        if "not_your_turn" in str(e):
            tick += 1
            continue
        log_lines.append(f"  ❌  [{seat}] {e}")
        try:
            submit_remote_action(store, match_id, agent_id, tick, {"type": "pass"})
            tick += 1
            action_count += 1
        except ValueError:
            break

# ═══════════════════════════════════════════════════════════════════════
# Step 4: 输出结果
# ═══════════════════════════════════════════════════════════════════════

print()
print("═" * 50)

if engine.is_terminal(state):
    result = engine.get_result(state)
    print(f"🏆 比赛结束！共 {action_count} 步")

    fo = result.get("finish_order", [])
    print(f"   出牌顺序: {fo}")
    if fo:
        seat_rank = {}
        for i, s in enumerate(fo):
            seat_rank[s] = i + 1
        for p in agents:
            s = p.get("seat", "?")
            r = seat_rank.get(s, "?")
            print(f"   {s:12s} → 第 {r} 名")

    # 最终手牌
    for s in ["player_1", "player_2", "player_3", "player_4"]:
        remaining = state["hands"].get(s, [])
        done = "✅ 头游" if s in state["finished"] else f"剩余 {len(remaining)} 张"
        print(f"   {s}: {done}")
else:
    print(f"⚠️  比赛未完成（已达最大步数 {MAX_ACTIONS}）")
    for s in ["player_1", "player_2", "player_3", "player_4"]:
        remaining = state["hands"].get(s, [])
        done = "✅" if s in state["finished"] else f"剩余 {len(remaining)} 张"
        print(f"   {s}: {done}")

print()
print("📎 观测链接:")
print(f"   🎮 观战:    {BASE}/spectate")
print(f"   🃏 成绩卡:  {BASE}/card/{match_id}")
print(f"   📋 详情:    {BASE}/api/matches/{match_id}")
print(f"   📜 公开回放: {BASE}/api/matches/{match_id}/replay/public")
print()

# 保存回放
replay_path = f"/tmp/guandan_replay_{match_id[:8]}.json"
with open(replay_path, "w") as f:
    json.dump({
        "match_id": match_id,
        "result": engine.get_result(state) if engine.is_terminal(state) else None,
        "replay": rm.get("replay", []),
    }, f, ensure_ascii=False, indent=2)
print(f"💾 回放已保存: {replay_path}")
print()

# 打印前 30 条关键日志
print("📜 关键出牌记录（前 30 步）:")
for line in log_lines[:30]:
    print(line)
if len(log_lines) > 30:
    print(f"   ... 共 {len(log_lines)} 步，完整记录见回放文件")
