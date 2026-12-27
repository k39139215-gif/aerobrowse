#!/usr/bin/env bash
set -euo pipefail
repo=/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed
out=/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/memory-production-20261212
runtime=/home/kartik/aerobrowse-linux
cd "$repo"
case "$1" in
static)
  exec > "$out/static.txt" 2>&1
  "$runtime/venv/bin/ruff" format benchmarks/phase2/memory_gate.py tests/test_memory_gate.py
  "$runtime/venv/bin/ruff" check aerobrowse tests benchmarks/agent benchmarks/phase2/memory_gate.py examples/agent_sdk.py examples/agent_mcp.py
  "$runtime/venv/bin/ruff" format --check aerobrowse tests benchmarks/agent benchmarks/phase2/memory_gate.py examples/agent_sdk.py examples/agent_mcp.py
  "$runtime/venv/bin/mypy" aerobrowse --ignore-missing-imports --check-untyped-defs
  "$runtime/venv/bin/mypy" benchmarks/phase2/memory_gate.py --explicit-package-bases --follow-imports=silent --ignore-missing-imports --check-untyped-defs
  ;;
rust)
  exec > "$out/rust.txt" 2>&1
  export CARGO_HOME="$runtime/cargo-home" RUSTUP_HOME="$runtime/rustup-home" CARGO_TARGET_DIR="$runtime/target"
  export PATH="$CARGO_HOME/bin:$PATH"
  cd rust_core
  cargo fmt --check
  cargo clippy --locked --all-targets --all-features -- -D warnings
  cargo test --locked
  ;;
python)
  exec > "$out/python.txt" 2>&1
  bash scripts/run-portable-linux.sh -- "$runtime/venv/bin/python" -m pytest -q -p no:cacheprovider --junitxml="$out/python.xml"
  ;;
esac
