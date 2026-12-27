"""Repeat the browser arm without loading a competitor or changing the scorer."""
import hashlib
import json
import os
import platform
import sys
import tracemalloc
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from benchmarks.compatibility.fixtures import HELD_OUT, ROOT, TRUTH, cases, fixture_servers
from benchmarks.head_to_head.runner import run_cell
from benchmarks.phase2.memory_gate import verify_freeze
from benchmarks.provenance import source_metadata

sys.path.insert(0, str(TRUTH.parent))
from test_frameworks import server

out = Path(sys.argv[1]).resolve()
assert not out.is_relative_to(ROOT)
assert not (sys.gettrace() or sys.getprofile() or tracemalloc.is_tracing())
frozen = json.loads((out / 'freeze.json').read_bytes())
verify_freeze(ROOT, frozen)
baseline = json.loads((ROOT / 'evidence/head-to-head/source.json').read_bytes())
paths = {p: digest for p, digest in baseline['inputs'].items() if 'tests/compatibility/' in p}
assert len(paths) == 6
assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest for p, digest in paths.items())
source = source_metadata()
assert source['source_sha256'] == frozen['source_sha256']
meta = dict(source=source, commit=frozen['commit'], inputs=paths, platform=platform.platform(),
            python=sys.version, executable=sys.executable, cpus=len(os.sched_getaffinity(0)), tracing=False)
with (out / 'source.json').open('x') as stream:
    json.dump(meta, stream, indent=2)
held = json.loads(HELD_OUT.read_bytes())
fixtures = cases() + held
pages = {'/' + c['id']: c['html'] for c in held}
pages['/sponsor'] = '<p>Sponsor copy</p>'
with ExitStack() as stack:
    common = stack.enter_context(fixture_servers(pages))
    origins = {c['id']: stack.enter_context(server(c['framework'])) if 'framework' in c else common for c in fixtures}
    with (out / 'results.jsonl').open('x') as stream:
        for r in range(1, 4):
            for case in fixtures:
                row = run_cell(case, origins[case['id']], 'B', None, r)
                print(json.dumps(row, separators=(',', ':')), file=stream)
                stream.flush()
                print(r, case['id'], len(row['requests']), row['warm_ms'], row['memory']['valid'], flush=True)
                if row['survivors'] or row['wrapper_cgroup_left']:
                    raise RuntimeError('Unresolved cleanup')
verify_freeze(ROOT, frozen)
assert source == source_metadata()
assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest for p, digest in paths.items())
print('Verified freeze and framework inputs', flush=True)
