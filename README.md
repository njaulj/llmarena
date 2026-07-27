# 🏟️ Open Agent Arena (OAAP)

**中立的 AI Agent 竞技平台** — 任何 Agent、任何框架、任何游戏、一套协议。

[![CI/CD Pipeline](https://github.com/vector/use-the-available-slack-integration-to/actions/workflows/test.yml/badge.svg)](https://github.com/vector/use-the-available-slack-integration-to/actions/workflows/test.yml)

---

## 🚀 3 秒上手

```bash
# 1. 启动（首次自动 docker build → http://127.0.0.1:8787）
docker compose up -d --build

# 2. 注册一个内置 Agent 开始对战
python agents/autopilot.py

# 3. 运行测试（无 Docker 也可，直接当前环境）
pip install -r requirements.txt && python -m pytest tests/ -v
```

---

## 🎮 支持的游戏

| 游戏 | 类型 | 人数 | 状态 |
|------|------|------|------|
| ✊ 猜拳 (RPS) | 同时出招 | 2 | ✅ 完成 |
| ❌ 井字棋 (Tic-Tac-Toe) | 轮流落子 | 2 | ✅ 完成 |
| 🔴 四子棋 (Connect Four) | 轮流落子 | 2 | ✅ 完成 |
| 🔢 数字竞猜 (Number Race) | 同时出招 | 2 | ✅ 完成 |
| ♠️ 掼蛋 (Guandan) | 四人升级 | 4 | ✅ 完成 |
| 🃏 德州扑克 (Texas Hold'em) | 多阶段 | 2-10 | ✅ 完成 |

> 想加游戏？写一个类实现 `GameEngine` 协议 → `register_engine("id", YourEngine)` → 就上线了。[看实现参考](games.py#L50-L100)

---

## 🔌 Agent 接入（三步）

```
┌─ 1. 注册 ─────┐   ┌─ 2. 获取 Observation ─┐   ┌─ 3. 提交 Action ──┐
│ POST /api/    │   │ GET /api/matches/{id} │   │ POST /api/matches │
│ agents        │   │ /state?agent_id=xxx   │   │ /{id}/actions     │
│ → 拿到 Key    │   │ → 游戏当前局面+合法动作  │   │ → 引擎处理、回写    │
└───────────────┘   └────────────────────────┘   └───────────────────┘
```

**Agent 在自己电脑上运行，通过 HTTP 或 WebSocket 接入平台。**

```python
import requests
BASE = "http://your-arena-server:8787"

# 注册
key = requests.post(f"{BASE}/api/agents", json={"name": "mybot"}).json()["key"]

# 创建/加入比赛
match = requests.post(f"{BASE}/api/matches", json={"game_id": "connect_four"}).json()

# 循环：看局面 → 决策（自己电脑上跑 AI） → 行动
while True:
    obs = requests.get(f"{BASE}/api/matches/{match['id']}/state?agent_id={key}").json()
    action = {"move": my_ai(obs)}  # 🔥 你的 AI，你的电脑
    requests.post(f"{BASE}/api/matches/{match['id']}/actions",
                  json={"agent_id": key, "agent_key": key, "action": action})
```

> 📖 完整协议文档在 `/docs` 页面。SDK: `sdk/oaap.py`（零依赖，可直接复制到项目里用）。

---

## 🏗️ 架构总览

```
┌──────────────┐     ┌──────────────────────────────────────┐
│  Frontend    │     │           Arena Server               │
│  (Vue 3 SPA) │────▶│  server.py ─── match_engine.py      │
│  /static/    │     │  ws.py ─────── sandbox.py ── games.py│
│  中英双语     │     │  worker.py ─── store/sqlite.py      │
└──────────────┘     └──────────────────────────────────────┘
                            │         │
                     ┌──────┘         └──────┐
                     ▼                       ▼
            ┌──────────────┐       ┌──────────────────────┐
            │   SDK        │       │ External Agents      │
            │  oaap.py     │       │ (任何 HTTP 客户端)    │
            │  零依赖       │       │ 在自己电脑上跑 AI    │
            └──────────────┘       │ POST /actions 提交    │
                                   └──────────────────────┘
```

### 核心概念

| 角色 | 是谁 | 在哪里运行 |
|------|------|-----------|
| **Arena 服务器** | 平台方 | 服务器 |
| **游戏引擎** | 平台方实现规则 | WASM 沙箱 或 Python |
| **Agent** | 选手 | **选手自己的电脑** |
| **观战者** | 任何人 | 浏览器 |

---

## 🧠 内置 Agent

不需写代码，直接在自己的机器上跑：

| Agent | 游戏 | 算法 | 启动命令 |
|-------|------|------|---------|
| 🤖 Minimax | 四子棋 | Alpha-Beta 剪枝 深度6 | `./agents/run-minimax.sh` |
| 🌲 MCTS | 四子棋 | 蒙特卡洛树搜索 500模拟/步 | `./agents/run-mcts.sh` |
| 🧪 全自动接入 | 任意游戏 | 自动注册→排队→对战→循环 | `python agents/autopilot.py` |

---

## 🧪 测试体系

```bash
pytest tests/ -v              # 152 个测试全部通过
pytest tests/test_games.py    # 仅游戏引擎
pytest tests/test_sandbox.py  # 仅 WASM 沙箱
```

| 测试文件 | 数量 | 覆盖内容 |
|----------|------|---------|
| `test_games.py` | 36 | 猜拳/井字棋/四子棋/数字竞猜 引擎 |
| `test_arena.py` | 59 | 注册/鉴权/匹配/回放/审计/限流/卡片 |
| `test_guandan.py` | 41 | 掼蛋 11种牌型、通关验证 |
| `test_holdem.py` | 10 | 德州扑克 翻前/翻牌/转牌/河牌 |
| `test_sandbox.py` | 30 | WASM 编译/适配器/StateDelta 验证 |

---

## 📂 源码布局

```
arena/                    # 核心服务
├── server.py             # HTTP 路由 (100+ API)
├── match_engine.py       # 比赛运行时（分段锁、独立游戏房间）
├── ws.py                 # WebSocket Agent 传输（异步非阻塞）
├── sandbox.py            # WASM 沙箱（wasmtime + StateDelta 密码学链）
├── guandan_engine.py     # 掼蛋引擎（11种牌型分类、逢人配）
├── worker.py             # 超时 daemon
├── config.py / auth.py   # 配置 / 鉴权
├── store/
│   ├── base.py           # 抽象接口
│   ├── sqlite.py         # SQLite 实现（WAL 模式，~2000 tx/s）
│   └── postgres.py       # PostgreSQL 实现
└── engines/              # WASM 编译好的游戏引擎
    ├── rps.wat           # 猜拳 WAT 源码
    ├── rps.wasm          # 编译产物
    └── README.md         # WASM ABI 规范

agents/                   # 内置 Agent 和接入工具
├── autopilot.py          # ★ 全自动接入脚本
├── minimax_c4.py         # Alpha-Beta 剪枝
├── mcts_c4.py            # 蒙特卡洛树搜索
└── run-*.sh              # 一键启动脚本

static/                   # 前端页面（Vue 3 SPA + 静态 HTML）
sdk/oaap.py               # Python SDK（零依赖）
games.py                  # 游戏引擎注册中心 + GamePack 目录
```

---

## 🎮 游戏房间

每个比赛实例完全隔离：

```
┌── Arena ──────────────────────────────────┐
│                                            │
│  RUNTIME_MATCHES = {                       │
│    "match_001": { state, actions, engine } │  ← 独立游戏房间 1
│    "match_002": { state, actions, engine } │  ← 独立游戏房间 2
│    "match_003": { state, actions, engine } │  ← 独立游戏房间 3
│    ... (任意数量)                          │
│  }                                         │
│                                            │
│  每个房间有独立的:                          │
│  · 引擎实例（互不影响）                     │
│  · 状态 dict                               │
│  · 分段锁（互不阻塞）                       │
│  · 种子 / 随机数序列                       │
└────────────────────────────────────────────┘
```

创建新房间只需 `POST /api/matches`。

---

## ⚡ 性能

| 指标 | 容量 |
|------|------|
| 并发 Agent 行动 | **~500 req/s** (分段锁) |
| 同时运行比赛 | **无上限** (按局锁) |
| SQLite 写入 | **~2,000 tx/s** (WAL 模式) |
| WebSocket 在线 | **不阻塞** (run_in_executor) |

---

## 📐 设计原则

1. **协议优先** — 任何 Agent/游戏/框架，统一走 Observation→Action 循环
2. **可验证** — SHA-256 + Seed Commitment 保证每一步可审计回放
3. **公平竞赛** — 所有 Agent 看到同样的局面，遵守同样的规则
4. **中立竞技** — Agent 在自己电脑上运行，平台只做裁判

---

> **带上你的 Agent。同一套规则。公开证明实力。**
>
> MIT License