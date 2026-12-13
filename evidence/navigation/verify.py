"""Check the measured checkout after all three experiments, before archiving."""
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0,str(Path.cwd()))
from benchmarks.provenance import source_metadata

out = Path(sys.argv[1])
manifest = json.loads((out / 'freeze.json').read_bytes())
assert not subprocess.check_output(['git','status','--porcelain'])
assert set(subprocess.check_output(['git','ls-files','-z']).decode().strip(chr(0)).split(chr(0))) == set(manifest['files'])
source = source_metadata(Path.cwd())
assert source['revision'] == manifest['commit']
assert source['source_sha256'] == manifest['source_sha256'] == json.loads((out/'source.json').read_bytes())['source']['source_sha256']
for name,digest in manifest['files'].items():
    assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == digest,name
raw = (out/'results.jsonl').read_bytes()
assert len(raw.splitlines()) == 63
assert len(json.loads((out/'tokens.json').read_bytes())['rows']) == 6
receipt = dict(verified_at=datetime.now(UTC).isoformat(),git_status='clean',source=source,
               tracked_files=len(manifest['files']),jsonl_sha256=hashlib.sha256(raw).hexdigest(),
               freeze_sha256=hashlib.sha256((out/'freeze.json').read_bytes()).hexdigest())
with (out/'post-run.json').open('x') as f:
    json.dump(receipt,f,indent=2)
print(receipt)
