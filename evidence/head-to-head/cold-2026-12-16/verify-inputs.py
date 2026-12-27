import gzip
import hashlib
import importlib.util
import json
import subprocess
import tarfile
from pathlib import Path

run=Path('/var/tmp/aero-p3-w3OoWi1x/resume-20261216')
repo=Path('/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed')
out=repo/'evidence/head-to-head/cold-2026-12-16'
source=json.loads((out/'source.json').read_text())
assert source['cold_only'] is True and source['requests_per_cell']==1
actual={name:hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in source['inputs']}
assert actual==source['inputs']
from benchmarks.provenance import source_metadata
assert source_metadata(run/'after')==source['source']
assert json.loads((run/'gate-3b/source-before.json').read_text())==source['source']
preserved={}
with tarfile.open('/mnt/c/Users/kartik/Documents/Codex/2026-12-13/cont/work/original-head-to-head-2d24b85.tar') as archive:
    for member in archive:
        if not member.isfile():
            continue
        name=member.name
        expected=archive.extractfile(member).read()
        content=(repo/name).read_bytes()
        assert expected==content or expected.replace(b'\r\n',b'\n')==content.replace(b'\r\n',b'\n'),name
        preserved[name]=hashlib.sha256(content).hexdigest()
raw=(run/'cold-only-run/results.jsonl').read_bytes()
assert gzip.decompress((out/'results.jsonl.gz').read_bytes())==raw
audit=json.loads((out/'audit.json').read_text())
assert audit['raw_sha256']==hashlib.sha256(raw).hexdigest()
rows=[json.loads(line) for line in raw.splitlines()]
assert len(rows)==252 and all(len(r['requests'])==1 for r in rows)
result={'source':source['source'],'preserved_original_files':preserved,'raw_sha256':audit['raw_sha256'],'rows':len(rows),'all_single_requests':True,'warm_requests':0}
result['unchanged_inputs']={name:hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in source['inputs']}==source['inputs']
assert result['unchanged_inputs']
(out/'verification.json').write_text(json.dumps(result,indent=2))
print('Verified',len(preserved),'original files,',len(rows),'cold rows and all input hashes')
