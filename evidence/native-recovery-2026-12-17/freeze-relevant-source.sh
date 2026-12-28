#!/usr/bin/env bash
set -euo pipefail
export REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
export PYTHONPATH="$REPO_ROOT"/evidence/native-recovery-2026-12-17/thread-diagnostic
"$HOME"/aerobrowse-linux/venv/bin/python - <<'PY'
import hashlib, json, shutil
from pathlib import Path
import trace
import os
source = Path(os.environ['REPO_ROOT'])
dest = Path('/var/tmp/aero-thread-fix-frozen')
if dest.exists(): shutil.rmtree(dest)
dest.mkdir()
files = {}
for name in trace.SOURCE_FILES:
    src = source / name
    out = dest / name
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, out)
    files[name] = hashlib.sha256(out.read_bytes()).hexdigest()
canonical = json.dumps(files, sort_keys=True, separators=(',', ':')).encode()
manifest = {'commit':'thread-fix:4d3639d','files':files,'source_sha256':hashlib.sha256(canonical).hexdigest()}
(dest/'freeze.json').write_text(json.dumps(manifest, indent=2)+'\n')
print(json.dumps(manifest, indent=2))
PY
