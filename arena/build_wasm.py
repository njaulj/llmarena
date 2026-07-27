#!/usr/bin/env python3
"""WASM game engine build tool for Arena.

Compile WAT (WebAssembly Text Format) → .wasm binary, verify engine exports,
and register the engine for use with the Arena sandboxed runtime.

Usage:
    # Compile a WAT engine to WASM
    python -m arena.build_wasm compile arena/engines/rps.wat

    # List all available engines and their exports
    python -m arena.build_wasm list

    # Verify a .wasm engine's exports match expected ABI
    python -m arena.build_wasm verify arena/engines/rps.wasm
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path


def cmd_compile(args: argparse.Namespace) -> int:
    """Compile a .wat file to .wasm."""
    from arena.sandbox import compile_wat_to_wasm_bytes

    wat_path = Path(args.wat_path)
    if not wat_path.is_file():
        print(f"Error: file not found: {wat_path}", file=sys.stderr)
        return 1

    wat = wat_path.read_text()
    try:
        wasm_bytes = compile_wat_to_wasm_bytes(wat)
    except Exception as e:
        print(f"Error compiling {wat_path}: {e}", file=sys.stderr)
        return 1

    out_path = wat_path.with_suffix(".wasm")
    out_path.write_bytes(wasm_bytes)
    digest = hashlib.sha256(wasm_bytes).hexdigest()

    print(f"Compiled: {wat_path} → {out_path}")
    print(f"  Size:   {len(wasm_bytes):,} bytes")
    print(f"  SHA256: {digest}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    """List all WASM engines in the engines directory."""
    from arena.sandbox import WASM_ENGINES_DIR

    engines_dir = Path(WASM_ENGINES_DIR)
    if not engines_dir.is_dir():
        print(f"Engines directory not found: {engines_dir}", file=sys.stderr)
        return 1

    wasm_files = sorted(engines_dir.glob("*.wasm"))
    wat_files = sorted(engines_dir.glob("*.wat"))

    if not wasm_files and not wat_files:
        print(f"No engine files found in {engines_dir}")
        return 0

    print(f"WASM engines in {engines_dir}:")
    for f in wasm_files:
        size = f.stat().st_size
        print(f"  {f.name:<20s}  {size:>8,} bytes  (compiled)")

    if wat_files:
        print(f"\nWAT sources (not yet compiled):")
        for f in wat_files:
            if f.with_suffix(".wasm") not in wasm_files:
                print(f"  {f.name}  →  run `build_wasm compile {f}`")

    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    """Verify a .wasm engine's exports match a recognised ABI."""
    from arena.sandbox import load_wasm_engine

    wasm_path = args.wasm_path
    try:
        adapter = load_wasm_engine(wasm_path)
    except Exception as e:
        print(f"Error loading {wasm_path}: {e}", file=sys.stderr)
        return 1

    exports = list(adapter.exports.keys())
    print(f"Engine: {wasm_path}")
    print(f"  Exports ({len(exports)}): {', '.join(exports)}")

    # Detect ABI
    rps_abi = {"set_actions", "execute", "get_round", "get_p1_score",
               "get_p2_score", "is_terminal", "get_winner", "memory"}
    json_abi = {"engine_tick", "memory"}

    rps_match = rps_abi.intersection(exports)
    json_match = json_abi.intersection(exports)

    if len(rps_match) >= 6:
        print(f"  ✓ RPS ABI detected ({len(rps_match)}/{len(rps_abi)} exports)")
    elif json_match:
        print(f"  ✓ JSON ABI detected")
    else:
        print(f"  ? Unknown ABI — no recognised export pattern")
        print(f"    Expected RPS ABI: {', '.join(sorted(rps_abi))}")
        print(f"    Expected JSON ABI: engine_tick, memory")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="WASM game engine build tool for Arena",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # compile
    p_compile = sub.add_parser("compile", help="Compile .wat → .wasm")
    p_compile.add_argument("wat_path", help="Path to .wat file")

    # list
    p_list = sub.add_parser("list", help="List available engines")

    # verify
    p_verify = sub.add_parser("verify", help="Verify .wasm engine exports")
    p_verify.add_argument("wasm_path", help="Path to .wasm file")

    args = parser.parse_args()

    if args.command == "compile":
        return cmd_compile(args)
    elif args.command == "list":
        return cmd_list(args)
    elif args.command == "verify":
        return cmd_verify(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
