#!/usr/bin/env bash
set -euo pipefail
run=/var/tmp/aero-p3-w3OoWi1x/resume-20261216
repo=/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed
exec > "$run/cold-only.log" 2>&1
trap 'status=$?; printf "%s\n" "$status" > "$run/cold-only.exit"' EXIT
for name in ground_truth.json held_out.json; do
  cp "$repo/tests/compatibility/$name" "$run/after/tests/compatibility/$name"
done
cp "$run/cold-only-red.txt" "$repo/evidence/head-to-head/cold-2026-12-16/red.txt"
cp "$run/cold-only-green.txt" "$repo/evidence/head-to-head/cold-2026-12-16/focused.txt"
cp "$run/cold-only-green.xml" "$repo/evidence/head-to-head/cold-2026-12-16/focused.xml"
cd "$run/after"
export PYTHONPATH="$PWD"
date -u --iso-8601=seconds
/home/kartik/aerobrowse-linux/venv/bin/python -m benchmarks.head_to_head.runner \
  /home/kartik/aerobrowse-linux/obscura-v0.2.9-benchmark/obscura \
  "$run/cold-only-run" --cold-only
date -u --iso-8601=seconds
