#!/usr/bin/env bash
set -euo pipefail
run=/var/tmp/aero-engine-spike-20261216
exec > "$run/m2-driver.txt" 2>&1
trap 'result=$?; printf "%s\n" "$result" > "$run/m2.exit"' EXIT
cd "$run/source"
export PYTHONPATH="$PWD"
/home/kartik/aerobrowse-linux/venv/bin/python experiments/engine_spike/build_host.py > "$run/build-host-final.txt" 2>&1
bash scripts/run-portable-linux.sh -- /home/kartik/aerobrowse-linux/venv/bin/python -m pytest -q -p no:cacheprovider experiments/engine_spike/test_arena.py experiments/engine_spike/test_runtime.py experiments/engine_spike/test_network.py tests/test_security.py tests/test_transport_pool.py tests/test_transport_tls.py -rs > "$run/pre-matrix-checks.txt" 2>&1
/home/kartik/aerobrowse-linux/venv/bin/python -m experiments.engine_spike.matrix "$run/m2"
