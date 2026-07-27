# ⚡ Arena WASM Game Engines

WASM 沙箱游戏引擎。编译为 `.wasm` 后由 Arena 执行，每步产出可验证的 `StateDelta` 密码学链。

---

## 🚀 快速上手

```bash
# 编译 .wat → .wasm
python -m arena.build_wasm compile arena/engines/rps.wat

# 查看所有引擎
python -m arena.build_wasm list

# 验证 .wasm 文件
python -m arena.build_wasm verify arena/engines/rps.wasm
```

---

## 🧱 架构

```
.wat / .rs / .c / .go  →  compile  →  .wasm
                                          │
                              load_wasm_engine("rps")
                                          │
                              _WasmtimeRuntimeAdapter
                               .execute(state, actions)
                                          │
                                   ┌──────┴──────┐
                                   ▼              ▼
                              RPS ABI        JSON ABI
                           (简单整数参数)    (复杂 JSON 状态)
                                   │              │
                                   ▼              ▼
                              StateDelta (hash 链、可审计回放)
```

---

## 📡 ABI 规范

### RPS ABI — 简单整数游戏

每个导出函数使用 i32 参数和返回值，状态通过线性内存偏移量共享。

**导出函数：**

| 导出函数 | 签名 | 说明 |
|----------|------|------|
| `init(seed: i32) -> i32` | 初始化游戏（种子随机数） | |
| `set_actions(p1: i32, p2: i32)` | 写入两名玩家的动作到内存 | |
| `execute() -> i32` | 执行一回合（读取内存动作，更新状态） | |
| `get_round() -> i32` | 当前回合数 | |
| `get_p1_score() / get_p2_score() -> i32` | 玩家分数 | |
| `is_terminal() -> i32` | 1=游戏结束 | |
| `get_winner() -> i32` | 0=平局, 1=玩家1, 2=玩家2 | |
| `memory` | 线性内存（≥1 page） | |

**内存布局（参考 [rps.wat](rps.wat)）：**

| 偏移 | 字段 | 类型 |
|------|------|------|
| 0 | round | i32 |
| 4 | p1_score | i32 |
| 8 | p2_score | i32 |
| 12 | state (0=running, 1=terminal) | i32 |
| 16 | result (0=draw, 1=p1, 2=p2) | i32 |
| 20 | seed | i32 |
| 24 | p1_action | i32 |
| 28 | p2_action | i32 |

### JSON ABI — 复杂游戏

复杂状态游戏只需导出 `engine_tick`：

```
engine_tick(state_ptr: i32, state_len: i32,
            actions_ptr: i32, actions_len: i32) -> result_ptr: i32
```

输入/输出均为 JSON 字符串，通过线性内存传递。沙箱自动处理序列化。

---

## 📦 已有引擎

| 引擎 | 文件 | ABI | 说明 |
|------|------|-----|------|
| ✊ rps | [rps.wat](rps.wat) → [rps.wasm](rps.wasm) | RPS | 猜拳 (三局两胜) |

---

## ✏️ 添加新引擎

```bash
# 1. 创建 .wat 文件
cat > arena/engines/my_game.wat << 'EOF'
(module
  (memory (export "memory") 1)
  (func (export "init") (param i32) (result i32) ...)
  ...
)
EOF

# 2. 编译
python -m arena.build_wasm compile arena/engines/my_game.wat

# 3. 在代码中加载
from arena.sandbox import load_wasm_engine
adapter = load_wasm_engine("my_game")
state = {"round": 0, "p1_score": 0, "p2_score": 0, "terminal": 0}
delta = adapter.execute(state, {"p1": 0, "p2": 1})

# 4. 或用运行时代理
from arena.sandbox import SandboxRuntime
rt = SandboxRuntime(adapter)
delta = rt.execute_engine(state, {"p1": 0, "p2": 1}, seed_fragment="a1b2")
print(delta.new_state)
```

---

## 🌐 其他语言编译

| 语言 | 编译命令 |
|------|---------|
| **Rust** | `cargo build --target wasm32-unknown-unknown` |
| **C** | `clang --target=wasm32 -nostdlib -Wl,--export-all -o engine.wasm engine.c` |
| **AssemblyScript** | `npx asc engine.ts -o engine.wasm` |
| **Go** | `GOOS=wasip1 GOARCH=wasm go build -o engine.wasm engine.go` |

> 💡 参考 [rps.wat](rps.wat) 作为起点，它是完整可编译的 RPS 引擎（217 行 WAT）。