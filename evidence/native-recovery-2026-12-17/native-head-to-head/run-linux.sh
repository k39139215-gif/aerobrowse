#!/usr/bin/env bash
set -euo pipefail
repo=/var/tmp/aerobrowse-head2head-2f94b66
out=${AERO_H2H_OUT:-/var/tmp/aero-native-repair-h2h-20261219-r4}
python=/home/kartik/aerobrowse-linux/venv/bin/python
obscura=/home/kartik/aerobrowse-linux/obscura-v0.2.9-benchmark/obscura
before=/var/tmp/aero-native-recovery-20261217/before/aerobrowse
after=/var/tmp/aero-thread-fix-target/release/aerobrowse
chromium=/home/kartik/aerobrowse-linux/ms-playwright/chromium-1255/chrome-linux64/chrome
if [[ -e "$out" ]]; then
  printf "Refusing to overwrite existing run directory %s\n" "$out" >&2
  exit 2
fi
mkdir "$out"
exec > "$out/driver.log" 2>&1
trap 'status=$?; printf "%s\n" "$status" > "$out/driver.exit"; exit "$status"' EXIT
cd "$repo"
export PYTHONPATH="$repo"
sha256sum "$obscura" /home/kartik/aerobrowse-linux/obscura-v0.2.9-benchmark/obscura-worker "$before" "$after" "$chromium" > "$out/input-hashes.before.txt"
"$python" -c 'from benchmarks.provenance import source_metadata; import json; print(json.dumps(source_metadata(), sort_keys=True))' > "$out/source.before.json"
sudo -n "$python" -m benchmarks.head_to_head.runner \
  "$obscura" "$out/matrix" --cold-only --engines NDJA \
  --native-before "$before" --native-after "$after" --native-chromium "$chromium"
sha256sum "$obscura" /home/kartik/aerobrowse-linux/obscura-v0.2.9-benchmark/obscura-worker "$before" "$after" "$chromium" > "$out/input-hashes.after.txt"
"$python" -c 'from benchmarks.provenance import source_metadata; import json; print(json.dumps(source_metadata(), sort_keys=True))' > "$out/source.after.json"
cmp "$out/input-hashes.before.txt" "$out/input-hashes.after.txt"
cmp "$out/source.before.json" "$out/source.after.json"
