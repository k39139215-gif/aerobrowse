#!/usr/bin/env bash
set -euo pipefail
cd /mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed
runtime=/home/kartik/aerobrowse-linux
out=/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/memory-soak-20261212
exec > "$out/static-final.txt" 2>&1
"$runtime/venv/bin/ruff" check aerobrowse tests benchmarks/agent benchmarks/phase2/memory_gate.py examples/agent_sdk.py examples/agent_mcp.py
"$runtime/venv/bin/ruff" format --check aerobrowse tests benchmarks/agent benchmarks/phase2/memory_gate.py examples/agent_sdk.py examples/agent_mcp.py
"$runtime/venv/bin/mypy" aerobrowse --ignore-missing-imports --check-untyped-defs
"$runtime/venv/bin/mypy" benchmarks/phase2/memory_gate.py --explicit-package-bases --follow-imports=silent --ignore-missing-imports --check-untyped-defs
