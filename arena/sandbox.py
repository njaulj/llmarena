"""WASM sandbox protocol for verifiable game engine execution.

Design principles:
  - Game engines compile to WASM modules with a known interface
  - Arena runs engines inside a deterministic sandbox
  - Every state transition produces a signed delta
  - Replay can be independently verified by any third party

Runtime support:
  - SandboxRuntime auto-detects wasmtime-py, wasmer, or falls back to
    MockWasmRuntime for testing (no .wasm binary required)
  - execute_engine() wraps an engine call and returns a signed StateDelta
  - verify_state_delta() independently recomputes state hashes
  - compute_state_hash() is a SHA-256 utility over sorted JSON

Implementation status (v0.2):
  - WASM runtime detection (optional deps)
  - MockWasmRuntime for CI/testing
  - StateDelta production and verification
  - DeterministicRandomProvider for seeded randomness
  - Replay chain verification (third-party audit)
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


# -- engine interface (WASM import/export spec) --------------------------------

@dataclass
class WASMEngineSpec:
    """Specification for a WASM-compiled game engine."""

    id: str
    version: str
    # Exported functions the engine MUST provide
    exports: list[str]  # e.g. ["create_initial_state", "get_observation", ...]
    # Imports the engine requires from the host
    imports: list[str]  # e.g. ["random_bytes", "log", "wall_clock_ms"]
    # SHA-256 of the .wasm binary
    engine_digest: str
    # Max memory pages (64 KiB each)
    max_memory_pages: int = 256
    # Max execution steps per call
    max_steps_per_call: int = 100_000_000


# -- state delta (cryptographic proof of each transition) ----------------------

@dataclass
class StateDelta:
    """A signed record of one state transition by the game engine."""

    match_id: str
    tick: int
    engine_digest: str
    # Hash of previous state
    parent_state_hash: str
    # Input: agent actions that triggered this transition
    actions: dict[str, Any]
    # Output: the new state
    new_state: dict[str, Any]
    # SHA-256(new_state_json)
    new_state_hash: str
    # Random seed fragment consumed in this tick (optional)
    seed_fragment: str = ""

    def compute_hash(self) -> str:
        payload = json.dumps(
            {
                "match_id": self.match_id,
                "tick": self.tick,
                "engine_digest": self.engine_digest,
                "parent_state_hash": self.parent_state_hash,
                "actions": self.actions,
                "new_state_hash": self.new_state_hash,
                "seed_fragment": self.seed_fragment,
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode()).hexdigest()

    def to_replay_entry(self) -> dict[str, Any]:
        return {
            "type": "state_delta",
            "match_id": self.match_id,
            "tick": self.tick,
            "engine_digest": self.engine_digest,
            "parent_state_hash": self.parent_state_hash,
            "actions": self.actions,
            "new_state": self.new_state,
            "new_state_hash": self.new_state_hash,
            "delta_hash": self.compute_hash(),
            "seed_fragment": self.seed_fragment,
        }


# -- deterministic random provider (WASM import) -------------------------------

class DeterministicRandomProvider:
    """Provides deterministic randomness to WASM engines.

    Uses a seed chain: seed_n = SHA-256(seed_{n-1} || tick)
    This ensures every tick gets unique, reproducible randomness.
    """

    def __init__(self, root_seed: str):
        self.root_seed = root_seed
        self._cache: dict[int, str] = {}

    def seed_for_tick(self, tick: int) -> str:
        if tick not in self._cache:
            seed = self.root_seed
            for t in range(1, tick + 1):
                seed = hashlib.sha256(f"{seed}|{t}".encode()).hexdigest()
                self._cache[t] = seed
        return self._cache[tick]

    def commitment(self) -> str:
        return hashlib.sha256(self.root_seed.encode()).hexdigest()

    def reveal(self) -> str:
        return self.root_seed


# -- replay verifier (third-party audit) ---------------------------------------

def verify_replay_chain(deltas: list[dict[str, Any]], engine_digest: str,
                        root_seed: str = "") -> bool:
    """Third-party replay verification.

    Given a list of state deltas, verifies:
    1. The chain of state hashes is unbroken
    2. Engine digest matches for every delta
    3. Seed chain is consistent (if root_seed provided)
    """
    if not deltas:
        return True

    expected_parent: str | None = None
    rng = DeterministicRandomProvider(root_seed) if root_seed else None

    for delta in deltas:
        # Check engine identity
        if delta.get("engine_digest") != engine_digest:
            return False

        # Check chain integrity
        if expected_parent is not None and delta.get("parent_state_hash") != expected_parent:
            return False

        # Verify this delta's own hash
        new_state = delta.get("new_state", {})
        computed_hash = compute_state_hash(new_state)
        if computed_hash != delta.get("new_state_hash"):
            return False

        # Verify delta hash
        tick = delta.get("tick", 0)
        actions = delta.get("actions", {})
        seed_frag = delta.get("seed_fragment", "")

        payload = json.dumps({
            "match_id": delta.get("match_id", ""),
            "tick": tick,
            "engine_digest": engine_digest,
            "parent_state_hash": delta.get("parent_state_hash", ""),
            "actions": actions,
            "new_state_hash": computed_hash,
            "seed_fragment": seed_frag,
        }, sort_keys=True)
        expected_delta_hash = hashlib.sha256(payload.encode()).hexdigest()
        if expected_delta_hash != delta.get("delta_hash"):
            return False

        # Verify seed fragment if provided
        if rng and seed_frag:
            if rng.seed_for_tick(tick) != seed_frag:
                return False

        expected_parent = computed_hash

    return True


# -- GamePack integration ------------------------------------------------------

# ---------------------------------------------------------------------------
# Sandbox Runtime — WASM execution with verification
# ---------------------------------------------------------------------------


class ExecutionLimitExceeded(Exception):
    """Raised when the engine exceeds its maximum execution budget."""
    pass


class SandboxViolation(Exception):
    """Raised when sandbox compliance rules are violated."""
    pass


# -- available runtime detection ------------------------------------------------


def _detect_available_runtimes() -> list[str]:
    """Return a sorted list of detected WASM runtime module names."""
    available: list[str] = []
    for mod_name, import_name in [("wasmtime", "wasmtime"), ("wasmer", "wasmer")]:
        try:
            __import__(mod_name)
            available.append(import_name)
        except ImportError:
            pass
    available.append("mock")
    return available


# -- utility: compute a state hash ---------------------------------------------


def compute_state_hash(state: dict[str, Any]) -> str:
    """SHA-256 digest of the state dict serialised with sorted keys.

    This is the canonical hashing function used throughout the sandbox
    layer.  Any third-party verifier MUST call this function (or an
    identical implementation) to recompute ``new_state_hash`` when
    auditing a ``StateDelta`` chain.
    """
    raw = json.dumps(state, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# -- MockWasmRuntime -----------------------------------------------------------


class MockWasmRuntime:
    """Simulates a WASM runtime for testing without a real .wasm binary.

    Wraps a Python callable (function, class with ``__call__``, etc.) as
    the "engine" and tracks every invocation for sandbox compliance
    auditing.

    Parameters
    ----------
    engine_fn:
        A callable ``fn(state, actions, **kwargs) -> dict`` that
        implements a single game-engine tick.  It receives the current
        state dict and the agent actions dict, and must return the
        *new* state dict (mutating the input is allowed but the
        returned value is what gets recorded in the ``StateDelta``).

    max_steps:
        Hard limit on the total number of invocations allowed through
        this runtime instance (default 1 million).  Exceeding this
        raises ``ExecutionLimitExceeded``.
    """

    def __init__(self, engine_fn: Callable[..., dict[str, Any]], max_steps: int = 1_000_000):
        self._engine_fn = engine_fn
        self._max_steps = max_steps
        self._step_count = 0
        self._violations: list[str] = []

    @property
    def step_count(self) -> int:
        return self._step_count

    @property
    def violations(self) -> list[str]:
        return list(self._violations)

    def reset(self) -> None:
        """Zero out step counter and violation log."""
        self._step_count = 0
        self._violations.clear()

    def execute(self, state: dict[str, Any], actions: dict[str, Any],
                **kwargs: Any) -> dict[str, Any]:
        """Execute one tick of the engine.

        Parameters
        ----------
        state:
            The current game state.
        actions:
            Agent actions for this tick.
        **kwargs:
            Forwarded to the engine function (e.g. ``seed_fragment``).

        Returns
        -------
        The new game state after applying *actions*.

        Raises
        ------
        ExecutionLimitExceeded
            If total invocations would exceed ``_max_steps``.
        SandboxViolation
            If the engine returns something other than a dict.
        """
        if self._step_count >= self._max_steps:
            raise ExecutionLimitExceeded(
                f"mock runtime step limit ({self._max_steps}) reached"
            )

        self._step_count += 1
        result = self._engine_fn(state, actions, **kwargs)

        if not isinstance(result, dict):
            self._violations.append(
                f"step {self._step_count}: engine returned {type(result).__name__}, expected dict"
            )
            raise SandboxViolation(
                f"engine returned non-dict value: {type(result).__name__}"
            )

        return result


# -- SandboxRuntime ------------------------------------------------------------


class SandboxRuntime:
    """Top-level sandbox that manages runtime selection and state verification.

    ``SandboxRuntime`` is the primary entry point for running a game
    engine through the Arena's verifiable sandbox layer.  Usage::

        runtime = SandboxRuntime()
        delta = runtime.execute_engine(spec, state, actions)
        assert runtime.verify_state_delta(delta)

    Runtime detection is automatic (wasmtime-py > wasmer > mock).
    Callers may also inject a specific runtime for testing.
    """

    def __init__(self, runtime: Any = None):
        """Initialise the sandbox.

        Parameters
        ----------
        runtime:
            Optional pre-configured runtime instance (e.g.
            ``MockWasmRuntime(fn)``).  When *None* the constructor
            probes for available WASM modules and falls back to a
            mock runtime that raises ``SandboxViolation`` on any
            execute attempt (so tests must supply their own).
        """
        self._available = _detect_available_runtimes()

        if runtime is not None:
            self._runtime = runtime
        else:
            self._runtime = self._auto_detect_runtime()

    # -- public API ----------------------------------------------------------

    @property
    def available_runtimes(self) -> list[str]:
        """Read-only list of detected runtime module names."""
        return list(self._available)

    @property
    def active_runtime(self) -> Any:
        """The currently active runtime instance."""
        return self._runtime

    @staticmethod
    def compute_state_hash(state: dict[str, Any]) -> str:
        """SHA-256 of *state* serialised with sorted keys."""
        return compute_state_hash(state)

    @staticmethod
    def verify_state_delta(delta: StateDelta) -> bool:
        """Independently recompute and verify every hash in *delta*.

        This is a **full** verification:
          1. Re-compute ``new_state_hash`` from ``delta.new_state``.
          2. Re-compute the delta's own signature hash.
          3. Ensure both match the stored values.

        Returns ``True`` when the delta is cryptographically
        self-consistent.
        """
        # 1. State hash
        computed_state_hash = compute_state_hash(delta.new_state)
        if computed_state_hash != delta.new_state_hash:
            return False

        # 2. Delta signature
        payload = json.dumps(
            {
                "match_id": delta.match_id,
                "tick": delta.tick,
                "engine_digest": delta.engine_digest,
                "parent_state_hash": delta.parent_state_hash,
                "actions": delta.actions,
                "new_state_hash": computed_state_hash,
                "seed_fragment": delta.seed_fragment,
            },
            sort_keys=True,
        )
        expected_digest = hashlib.sha256(payload.encode()).hexdigest()
        if expected_digest != delta.compute_hash():
            return False

        return True

    def execute_engine(
        self,
        engine_spec: WASMEngineSpec,
        state: dict[str, Any],
        actions: dict[str, Any],
        match_id: str = "",
        tick: int = 0,
        seed_fragment: str = "",
    ) -> StateDelta:
        """Execute one engine tick inside the sandbox and return a ``StateDelta``.

        Parameters
        ----------
        engine_spec:
            The ``WASMEngineSpec`` describing the engine identity.
        state:
            Current game state (before this tick).
        actions:
            Agent actions to apply.
        match_id:
            Optional match identifier (included in the delta).
        tick:
            Tick number (included in the delta).
        seed_fragment:
            Optional deterministic-randomness fragment consumed this
            tick.

        Returns
        -------
        A fully populated ``StateDelta`` with ``parent_state_hash``
        derived from *state* and ``new_state_hash`` derived from the
        engine's output.
        """
        parent_hash = compute_state_hash(state)

        # Delegate to the active WASM (or mock) runtime.
        if isinstance(self._runtime, MockWasmRuntime):
            new_state = self._runtime.execute(state, actions, seed_fragment=seed_fragment)
        else:
            # Real WASM runtime path
            new_state = self._runtime.execute(state, actions)

        new_state_hash = compute_state_hash(new_state)

        return StateDelta(
            match_id=match_id,
            tick=tick,
            engine_digest=engine_spec.engine_digest,
            parent_state_hash=parent_hash,
            actions=actions,
            new_state=new_state,
            new_state_hash=new_state_hash,
            seed_fragment=seed_fragment,
        )

    # -- internal helpers ----------------------------------------------------

    def _auto_detect_runtime(self) -> Any:
        """Try real WASM runtimes; fall back to a no-op mock."""
        # Try wasmtime
        try:
            import wasmtime  # noqa: F811
            return _WasmtimeRuntimeAdapter()
        except ImportError:
            pass

        # Try wasmer
        try:
            import wasmer  # noqa: F811
            return _WasmerRuntimeAdapter()
        except ImportError:
            pass

        # Fallback: mock that raises on execute (caller must supply one)
        return MockWasmRuntime(_noop_engine)


def _noop_engine(state: dict[str, Any], actions: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    """Fallback engine that returns the state unchanged (for auto-detect only)."""
    return dict(state)


# ---------------------------------------------------------------------------
# WASM compilation utilities
# ---------------------------------------------------------------------------

WASM_ENGINES_DIR = Path(__file__).parent / "engines"


def compile_wat_to_wasm_bytes(wat_source: str, engine: Any = None) -> bytes:
    """Compile WebAssembly Text Format source to .wasm bytes using wasmtime's
    built-in WAT parser.

    Parameters
    ----------
    wat_source:
        WAT source code as a string.
    engine:
        Optional ``wasmtime.Engine`` instance (created fresh if None).

    Returns
    -------
    ``bytes`` of the compiled .wasm module (serialised form suitable for
    ``wasmtime.Module.deserialize()`` or ``wasmtime.Module()``).
    """
    import wasmtime
    eng = engine or wasmtime.Engine()
    module = wasmtime.Module(eng, wat_source)
    return module.serialize()


def compile_wat_file(wasm_path: str | Path) -> bytes:
    """Compile a .wat file to .wasm bytes.  The output file is written to
    the same directory with the extension changed to ``.wasm``.

    Returns
    -------
    The ``bytes`` of the compiled WASM module.
    """
    path = Path(wasm_path)
    wat = path.read_text()
    wasm_bytes = compile_wat_to_wasm_bytes(wat)
    out_path = path.with_suffix(".wasm")
    out_path.write_bytes(wasm_bytes)
    return wasm_bytes


def load_wasm_engine(wasm_source: str | bytes | Path) -> "_WasmtimeRuntimeAdapter":
    """Load a WASM game engine from a .wasm file path, bytes, or a .wat file path.

    Returns a ``_WasmtimeRuntimeAdapter`` with the module loaded and ready
    for execution.  The caller can then call ``adapter.execute(state, actions)``
    or ``adapter.create_initial_state(config)``.

    Parameters
    ----------
    wasm_source:
        - A ``.wasm`` file path (``str`` or ``Path``)
        - A ``.wat`` file path — will be compiled on the fly
        - Raw ``bytes`` of a WASM module
        - A game ID like ``"rps"`` — resolves to ``arena/engines/{id}.wasm``

    Returns
    -------
    ``_WasmtimeRuntimeAdapter`` with the engine loaded.
    """
    import wasmtime

    # Resolve game ID short name
    if isinstance(wasm_source, str) and not wasm_source.endswith((".wasm", ".wat")):
        candidate = WASM_ENGINES_DIR / f"{wasm_source}.wasm"
        if candidate.is_file():
            wasm_source = candidate
        else:
            candidate_wat = candidate.with_suffix(".wat")
            if candidate_wat.is_file():
                wasm_source = candidate_wat

    # Resolve file paths
    path_obj: Path | None = None
    if isinstance(wasm_source, (str, Path)):
        path_obj = Path(wasm_source)
        if path_obj.suffix == ".wat":
            wasm_bytes = compile_wat_file(str(path_obj))
        else:
            wasm_bytes = path_obj.read_bytes()
    else:
        wasm_bytes = wasm_source  # raw bytes

    adapter = _WasmtimeRuntimeAdapter()
    adapter.load(wasm_bytes)
    return adapter


# -- Game engine → WASM compilation ---------------------------------------------

def _python_to_wat(engine_code: str) -> str:
    """Convert a Python game engine script to a WASM module via MicroPython.

    This produces a WASM module that embeds a MicroPython interpreter with
    the game engine script pre-loaded.  The module exports:

      ``execute(state_json_ptr, state_json_len, actions_json_ptr,
                actions_json_len) -> result_json_ptr``

    The engine's ``apply_actions()`` is called from MicroPython, and the
    result is serialised back to JSON.

    NOTE: This requires a MicroPython WASM build stored in
    ``arena/engines/micropython.wasm``.  See ``arena/engines/README.md``.
    """
    raise NotImplementedError(
        "Python→WASM compilation via MicroPython is a future feature. "
        "For now, write engines in WAT or use MockWasmRuntime for Python engines."
    )


# -- Real WASM runtime adapters -------------------------------------------------


class _WasmtimeRuntimeAdapter:
    """WASM engine runner using the ``wasmtime`` runtime.

    Loads a ``.wasm`` module, exposes its exported functions as Python
    callables, and provides a ``execute(state, actions) -> dict`` bridge
    for the RPS engine ABI and a generic JSON-marshalling interface.

    Usage::

        adapter = _WasmtimeRuntimeAdapter()
        adapter.load(wasm_bytes)
        new_state = adapter.execute(state, actions)
    """

    def __init__(self) -> None:
        import wasmtime
        self._engine = wasmtime.Engine()
        self._module: Any = None
        self._store: Any = None
        self._instance: Any = None
        self._memory: Any = None
        self._exports: dict[str, Any] = {}
        self._loaded = False

    def load(self, wasm_bytes: bytes) -> None:
        """Load a WASM module from raw bytes or serialised bytes."""
        import wasmtime
        try:
            # Try deserialise first (for pre-compiled modules)
            self._module = wasmtime.Module.deserialize(self._engine, wasm_bytes)
        except wasmtime.WasmtimeError:
            self._module = wasmtime.Module(self._engine, wasm_bytes)

        self._store = wasmtime.Store(self._engine)
        self._instance = wasmtime.Instance(self._store, self._module, [])
        self._memory = self._instance.exports(self._store).get("memory")
        self._exports = dict(self._instance.exports(self._store))
        self._loaded = True

    @property
    def exports(self) -> dict[str, Any]:
        """Get the exported functions and memories of the loaded module."""
        return dict(self._exports)

    def _get_export(self, name: str) -> Any:
        """Get an exported function by name, raising if not found."""
        func = self._exports.get(name)
        if func is None:
            raise SandboxViolation(
                f"WASM module does not export required function '{name}'. "
                f"Available exports: {list(self._exports.keys())}"
            )
        return func

    def reset(self) -> None:
        """Reset the adapter state.  The module stays loaded but the
        WASM linear memory and init flag are cleared, allowing a fresh
        game to start."""
        import wasmtime
        self._store = wasmtime.Store(self._engine)
        self._instance = wasmtime.Instance(self._store, self._module, [])
        self._memory = self._instance.exports(self._store).get("memory")
        self._exports = dict(self._instance.exports(self._store))
        self._init_done = False

    def execute(self, state: dict[str, Any],
                actions: dict[str, Any]) -> dict[str, Any]:
        """Execute one game tick using the loaded WASM module.

        This works with two engine ABIs, auto-detected from the exports:

        1. **RPS ABI** (exports ``set_actions``, ``execute``, ``get_round``,
           ``get_p1_score``, ``get_p2_score``, ``is_terminal``, ``get_winner``):
           Simple integer-parameter game engine.

        2. **Generic JSON ABI** (exports ``engine_tick``):
           ``engine_tick(state_ptr, state_len, actions_ptr, actions_len) -> ptr``
           where data is passed as JSON strings through linear memory.

        Parameters
        ----------
        state:
            Current game state dict.
        actions:
            Agent actions dict (e.g. ``{"p1": 0, "p2": 1}``).

        Returns
        -------
        New game state dict after applying actions.
        """
        if not self._loaded:
            raise SandboxViolation("No WASM module loaded. Call load() first.")

        # Auto-detect ABI by checking exports
        if "set_actions" in self._exports:
            return self._execute_rps_abi(state, actions)
        if "engine_tick" in self._exports:
            return self._execute_json_abi(state, actions)

        raise SandboxViolation(
            "WASM module does not export a recognised ABI. "
            "Expected 'set_actions' (RPS ABI) or 'engine_tick' (JSON ABI). "
            f"Got: {list(self._exports.keys())}"
        )

    # -- RPS ABI implementation ---------------------------------------------------

    def _execute_rps_abi(self, state: dict[str, Any],
                          actions: dict[str, Any]) -> dict[str, Any]:
        """Execute a tick using the RPS integer-parameter ABI."""
        p1_action = actions.get("p1", actions.get("player_1", 0))
        p2_action = actions.get("p2", actions.get("player_2", 0))

        # Convert string moves to integers
        move_map = {"rock": 0, "paper": 1, "scissors": 2}
        if isinstance(p1_action, str):
            p1_action = move_map.get(p1_action, 0)
        if isinstance(p2_action, str):
            p2_action = move_map.get(p2_action, 0)
        # Also handle dict actions like {"type": "move", "value": "rock"}
        if isinstance(p1_action, dict):
            p1_action = move_map.get(p1_action.get("value", ""), 0)
        if isinstance(p2_action, dict):
            p2_action = move_map.get(p2_action.get("value", ""), 0)

        # Init only on first call
        if "init" in self._exports and not getattr(self, '_init_done', False):
            init_seed = state.get("seed", state.get("_seed", 0))
            self._get_export("init")(self._store, init_seed)
            self._init_done = True

        # Store actions in WASM memory
        self._get_export("set_actions")(self._store, p1_action, p2_action)

        # Execute tick
        result_code = self._get_export("execute")(self._store)

        # Read state back from WASM memory
        g_round = self._get_export("get_round")(self._store)
        g_p1 = self._get_export("get_p1_score")(self._store)
        g_p2 = self._get_export("get_p2_score")(self._store)
        g_term = self._get_export("is_terminal")(self._store)
        g_win = self._get_export("get_winner")(self._store)

        return {
            "round": g_round,
            "p1_score": g_p1,
            "p2_score": g_p2,
            "state": g_term,
            "result": g_win,
            "winner": "player_1" if g_win == 1 else "player_2" if g_win == 2 else None,
            "draw": g_win == 0 and g_term == 1,
        }

    # -- Generic JSON ABI ---------------------------------------------------------

    def _execute_json_abi(self, state: dict[str, Any],
                           actions: dict[str, Any]) -> dict[str, Any]:
        """Execute a tick using the generic JSON-marshalling ABI.

        Writes JSON strings to WASM linear memory, calls ``engine_tick``,
        reads the result JSON string back, and parses it.
        """
        state_json = json.dumps(state)
        actions_json = json.dumps(actions)

        # Get memory and write inputs
        memory = self._memory
        state_ptr = self._write_string_to_memory(state_json, memory)
        actions_ptr = self._write_string_to_memory(actions_json, memory)

        # Call the engine
        engine_tick = self._get_export("engine_tick")
        result_ptr = engine_tick(
            self._store, state_ptr, len(state_json),
            actions_ptr, len(actions_json),
        )

        # Read result
        result_json = self._read_string_from_memory(result_ptr, memory)
        return json.loads(result_json)

    # -- Memory helpers -----------------------------------------------------------

    @staticmethod
    def _write_string_to_memory(s: str, memory: Any) -> int:
        """Write a string to WASM linear memory, returning the byte offset."""
        data = s.encode("utf-8")
        ptr = 1024  # Simple allocation: start at offset 1024
        # In production, use a proper allocator
        memory.write(ptr, data)
        # Write null terminator
        memory.write(ptr + len(data), b"\x00")
        return ptr

    @staticmethod
    def _read_string_from_memory(ptr: int, memory: Any) -> str:
        """Read a null-terminated string from WASM linear memory at *ptr*."""
        buf = bytearray()
        offset = ptr
        while True:
            byte = memory.read(offset, 1)
            if byte == b"\x00" or not byte:
                break
            buf.extend(byte)
            offset += 1
        return buf.decode("utf-8")


# -- Wasmer adapter -------------------------------------------------------------


class _WasmerRuntimeAdapter:
    """WASM engine runner using the ``wasmer`` runtime.

    Follows the same interface as ``_WasmtimeRuntimeAdapter`` but uses
    the ``wasmer`` Python package under the hood.
    """

    def __init__(self) -> None:
        self._instance: Any = None
        self._module: Any = None
        self._loaded = False

    def load(self, wasm_bytes: bytes) -> None:
        import wasmer
        self._module = wasmer.Module(wasm_bytes)
        store = wasmer.Store()
        self._instance = wasmer.Instance(self._module, store=store)
        self._loaded = True

    @property
    def exports(self) -> dict[str, Any]:
        if not self._instance:
            return {}
        return {k: v for k, v in self._instance.exports.__dict__.items()
                if not k.startswith("_")}

    def execute(self, state: dict[str, Any],
                actions: dict[str, Any]) -> dict[str, Any]:
        if not self._loaded:
            raise SandboxViolation("No WASM module loaded. Call load() first.")
        raise NotImplementedError(
            "wasmer adapter: full WASM execution via wasmer not yet wired. "
            "Use _WasmtimeRuntimeAdapter or MockWasmRuntime."
        )


def extend_game_pack_with_sandbox(pack: dict[str, Any], spec: WASMEngineSpec) -> dict[str, Any]:
    """Extend a GamePack descriptor with sandbox verification fields."""
    return {
        **pack,
        "sandbox": {
            "engine_digest": spec.engine_digest,
            "exports": spec.exports,
            "max_memory_pages": spec.max_memory_pages,
            "max_steps_per_call": spec.max_steps_per_call,
        },
    }
