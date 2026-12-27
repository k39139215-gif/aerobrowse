#!/usr/bin/env bash
set -euo pipefail
umask 0002
run=/var/tmp/aero-p3-w3OoWi1x/resume-20261216
cd "$run/after"
mkdir "$run/gate"
chown 1000:1000 "$run/gate"
chmod 2775 "$run/gate"
exec > "$run/gate-driver.log" 2>&1
trap 'status=$?; printf "%s\n" "$status" > "$run/gate.exit"' EXIT
export PYTHONPATH="$PWD"
/home/kartik/aerobrowse-linux/venv/bin/python -c 'import json; from benchmarks.provenance import source_metadata; print(json.dumps(source_metadata(),indent=2))' > "$run/gate/source-before.json"
for part in static rust python; do
  printf '%s %s started\n' "$(date -u --iso-8601=seconds)" "$part"
  bash evidence/head-to-head/validate.sh "$part" "$run/gate/$part"
  printf '%s %s passed\n' "$(date -u --iso-8601=seconds)" "$part"
done
/home/kartik/aerobrowse-linux/venv/bin/python -c 'import json; from benchmarks.provenance import source_metadata; print(json.dumps(source_metadata(),indent=2))' > "$run/gate/source-after.json"
cmp "$run/gate/source-before.json" "$run/gate/source-after.json"
