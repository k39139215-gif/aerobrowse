#!/usr/bin/env bash
set -euo pipefail
repo=/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed
out=/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/memory-soak-20261212
export PYTHONPATH="$repo"
exec > "$out/snapshot-probe-timed-console.txt" 2>&1
/bin/bash "$repo/scripts/run-portable-linux.sh" -- /home/kartik/aerobrowse-linux/venv/bin/python "$out/snapshot_probe.py"
