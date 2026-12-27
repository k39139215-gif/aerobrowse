#!/usr/bin/env bash
set -uo pipefail
repo=/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed
out=/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/memory-production-20261212
python=/home/kartik/aerobrowse-linux/venv/bin/python
cd "$repo" || exit 1
for name in control workload-1 workload-2; do
  if [[ "$name" == control ]]; then
    mode=control
    duration=(--warmup 0 --seconds 300 --shortened)
  else
    mode=workload
    duration=()
  fi
  bash scripts/run-portable-linux.sh -- "$python" -m benchmarks.phase2.memory_gate run "$mode" "$out/freeze.json" "$out/$name" --no-allocations "${duration[@]}" > "$out/$name-console.txt" 2>&1
  status=$?
  printf '%s run_exit=%s\n' "$name" "$status" >> "$out/run-status.txt"
  "$python" -m benchmarks.phase2.memory_gate analyze "$out/$name" > "$out/$name-analysis-console.txt" 2>&1
  status=$?
  printf '%s analysis_exit=%s\n' "$name" "$status" >> "$out/run-status.txt"
done
cat "$out/run-status.txt"
