"""Verify the original checkout in Windows Git before archiving any results."""
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

out=Path(__file__).resolve().parent
repo=Path.cwd()
sys.path.insert(0,str(repo))
from benchmarks.provenance import source_metadata


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args):
    return subprocess.check_output(["git",*args])


manifest=json.loads((out/"freeze.json").read_bytes())
source=json.loads((out/"matrix/source.json").read_bytes())
assert git("status","--porcelain")==b""
assert git("rev-parse","HEAD").decode().strip()==manifest["commit"]
assert git("diff","--name-only","e679595","HEAD","--","aerobrowse","rust_core","tests/compatibility","benchmarks/compatibility")==b""
assert manifest["source_sha256"]==source_metadata(repo)["source_sha256"]==source["source"]["source_sha256"]
assert set(git("ls-files","-z").decode().strip("\0").split("\0"))==set(manifest["files"])
for name,sha in manifest["files"].items():
    assert digest(repo/name)==sha,name
raw=out/"matrix/results.jsonl"
assert sum(1 for line in raw.open("rb"))==252
receipt={"verified_at":datetime.now(UTC).isoformat(),"git_status":"clean","commit":manifest["commit"],"source_sha256":manifest["source_sha256"],"tracked_files":len(manifest["files"]),"freeze_sha256":digest(out/"freeze.json"),"jsonl_sha256":digest(raw),"unchanged_since_e679595":["aerobrowse","rust_core","benchmarks/compatibility","tests/compatibility"]}
with (out/"post-run.json").open("x") as f:
    json.dump(receipt,f,indent=2)
print(receipt)
