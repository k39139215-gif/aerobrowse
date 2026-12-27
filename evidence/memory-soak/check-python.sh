#!/usr/bin/env bash
set -euo pipefail
repo=/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed
out=/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/memory-soak-20261212
exec > "$out/python-final.txt" 2>&1
/bin/bash "$repo/scripts/run-portable-linux.sh" -- /home/kartik/aerobrowse-linux/venv/bin/python -m pytest -q -p no:cacheprovider -m 'not browser' -k 'not two_hundred_worker_cycles_keep_resource_counts_flat' --junitxml="$out/python-final.xml"
