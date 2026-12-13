#!/usr/bin/env bash
set -euo pipefail
out=$(realpath -m "${2:?provide a new output directory outside the checkout}")
case "$out/" in "$(pwd -P)/"*) exit 2 ;; esac
mkdir "$out"
runtime=/home/kartik/aerobrowse-linux
case "$1" in
python)
  exec > "$out/python.txt" 2>&1
  bash scripts/run-portable-linux.sh -- "$runtime/venv/bin/python" -m pytest -q -p no:cacheprovider --junitxml="$out/python.xml"
  ;;
rust)
  exec > "$out/rust.txt" 2>&1
  export CARGO_HOME="$runtime/cargo-home" RUSTUP_HOME="$runtime/rustup-home" CARGO_TARGET_DIR="$runtime/target" CARGO_INCREMENTAL=0
  export PATH="$CARGO_HOME/bin:$PATH"
  cd rust_core
  cargo fmt --check
  cargo clippy --locked --all-targets --all-features -- -D warnings
  cargo test --locked
  ;;
static)
  exec > "$out/static.txt" 2>&1
  scope=(aerobrowse tests benchmarks/compatibility benchmarks/head_to_head benchmarks/agent benchmarks/phase2/memory_gate.py benchmarks/phase2/snapshot_observer.py benchmarks/phase2/run.py examples/agent_sdk.py examples/agent_mcp.py)
  "$runtime/venv/bin/ruff" check "${scope[@]}"
  "$runtime/venv/bin/ruff" format --check "${scope[@]}"
  "$runtime/venv/bin/mypy" aerobrowse --ignore-missing-imports --check-untyped-defs
  "$runtime/venv/bin/mypy" benchmarks/compatibility benchmarks/head_to_head benchmarks/phase2/memory_gate.py benchmarks/phase2/snapshot_observer.py benchmarks/phase2/run.py --explicit-package-bases --follow-imports=silent --ignore-missing-imports --check-untyped-defs
  ;;
esac
