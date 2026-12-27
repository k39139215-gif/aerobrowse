#!/usr/bin/env bash
# Run as the Linux observer from the checkout, with a fresh external directory.
set -euo pipefail
out="${1:?supply the directory containing freeze.json}"
python=/home/kartik/aerobrowse-linux/venv/bin/python
[[ -f "$out/freeze.json" && ! -e "$out/control" && ! -e "$out/workload" ]]
run() {
    local name=$1 status=0 analysis=0
    shift
    "$@" > "$out/$name-console.txt" 2>&1 || status=$?
    printf '%s run_exit=%s\n' "$name" "$status" >> "$out/run-status.txt"
    "$python" -m benchmarks.phase2.memory_gate analyze "$out/$name" > "$out/$name-analysis-console.txt" 2>&1 || analysis=$?
    printf '%s analysis_exit=%s\n' "$name" "$analysis" >> "$out/run-status.txt"
    [[ $status == 0 && -s "$out/$name/analysis.json" ]] || return 1
    if [[ "$name" == control ]]; then
        [[ $analysis == 1 ]]
    else
        [[ $analysis == 0 ]]
    fi
}
run control bash scripts/run-portable-linux.sh -- "$python" -m benchmarks.phase2.memory_gate run control "$out/freeze.json" "$out/control" --composed --no-allocations --warmup 0 --seconds 300 --shortened
run workload "$python" -m benchmarks.phase2.snapshot_observer "$out/freeze.json" "$out/workload"
cat "$out/run-status.txt"
