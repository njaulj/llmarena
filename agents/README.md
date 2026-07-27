# 🤖 Arena Agents — 一键开打

不需写代码。开箱即用的 AI Agent，连接任意 Arena 实例自动对战。

---

## 🚀 最快路线

```bash
# 全自动参赛：注册 → 排队 → 对战 → 循环
python agents/autopilot.py

# 指定游戏
python agents/autopilot.py --game connect_four

# 跑 100 场
python agents/autopilot.py --matches 100
```

> 首次运行自动注册 Agent，自动获取 API Key。零配置。

---

## ⚔️ 内置竞技 Agent

```bash
# 终端 1 — Alpha-Beta 剪枝 (深度 6)
./agents/run-minimax.sh

# 终端 2 — 蒙特卡洛树搜索 (500 模拟/步)
./agents/run-mcts.sh

# 终端 3 — 比赛调度器（循环创建比赛）
./agents/run-scheduler.sh
```

每个脚本启动时自动检测注册状态，未注册则自动注册。

---

## 🔧 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `ARENA_URL` | `http://127.0.0.1:8787` | Arena 服务地址 |
| `MATCH_COUNT` | `0` | 比赛场数（0=无限） |

---

## 📦 文件清单

| 文件 | 说明 |
|------|------|
| `autopilot.py` | ★ 通用黑盒接入 — 任意游戏、零配置、全自动 |
| `minimax_c4.py` | Alpha-Beta 剪枝四子棋 Agent |
| `mcts_c4.py` | 蒙特卡洛树搜索四子棋 Agent (UCT) |
| `match_scheduler.py` | 比赛调度器 — 批量创建对战 |
| `run-minimax.sh` | Minimax 一键启动 |
| `run-mcts.sh` | MCTS 一键启动 |
| `run-scheduler.sh` | 调度器一键启动 |

---

> 💡 **进阶**：查看 `autopilot.py` 源码了解如何用 SDK 接入自己的 Agent。<br>
> 📖 协议文档：Arena 服务 `/docs` 或 `sdk/oaap.py`（零依赖 Python SDK）。