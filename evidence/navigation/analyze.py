"""Replay the before and after Fidelity arms. Run from the repository root."""
import gzip
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path.cwd()))
from benchmarks.compatibility.fixtures import HELD_OUT, ROOT, cases
from benchmarks.head_to_head.report import add, distribution, quality, resources, table
from benchmarks.head_to_head.scoring import compare, evaluate, summarize

folder = Path(sys.argv[1])
output = Path(sys.argv[2])
fixtures = {c['id']:c for c in cases()+json.loads(HELD_OUT.read_bytes())}
expected = [(i,name) for i in (1,2,3) for name in fixtures]


def read(path):
    by_name = {name:[] for name in fixtures}
    rows = []
    raw = path.read_bytes()
    if path.suffix == '.gz':
        raw = gzip.decompress(raw)
    for line in raw.splitlines():
        r = json.loads(line)
        if r['engine'] == 'B':
            rows.append(r)
    assert [(r['round'], r['id']) for r in rows] == expected
    for r in rows:
        by_name[r['id']].append(r)
        assert not r['survivors'] and not r['wrapper_cgroup_left'] and not r['exit']
        req = r['requests']
        assert len(req) == 21 and not r.get('transport_failure')
        assert summarize([x['ms'] if x['metrics'] else None for x in req]) == (r['cold_ms'],r['warm_ms'])
        for x in req:
            m = evaluate(fixtures[r['id']],r['base'],'B',x['raw'])
            assert json.loads(json.dumps(m)) == x['metrics']
        peak = r['memory']['peak']
        assert r['memory']['valid'] and peak['complete'] and not peak['errors']
        assert sum(m['pss_bytes'] for m in peak['members']) == peak['pss_bytes'] > 0
        assert len(peak['members']) == peak['processes']
    print(path,hashlib.sha256(raw).hexdigest())
    print('samples',sum(r['memory']['samples'] for r in rows),'incomplete',sum(r['memory']['incomplete'] for r in rows))
    print('medians', [median(resources(r)[i] for r in rows) for i in range(4)])
    print('identities',len({tuple(p) for r in rows for p in r['memory']['observed']}))
    print('load',min(r['load'][0] for r in rows),max(r['load'][0] for r in rows))
    return by_name


def scores(rows):
    return [quality(x['metrics']) for r in rows for x in r['requests']]


def totals(rows):
    q = scores(rows)
    return [sum(value or 0 for value in col) for col in zip(*q)] + [sum(x[0] is None for x in q)]


before = read(ROOT/'evidence/head-to-head/results.jsonl.gz')
after = read(folder/('results.jsonl' if (folder/'results.jsonl').exists() else 'results.jsonl.gz'))
lines = ['# Direct Fidelity navigation by fixture', '',
         'Each page has 63 attempts per version. Quality entries show totals before → after. '
         'The last three pages are held out. A dash means no expectation. The raw stream retains every response.']
table(lines,['Page','Required found','Excluded','Correct actions','Cells matched','Returned actions','Failures'])
for name,c in fixtures.items():
    a,b = totals(before[name]),totals(after[name])
    values = []
    for i,key in enumerate(['must_appear','must_not_appear','actions','table_cells']):
        n = len(c.get(key,[]))*63
        values.append(f'{a[i]} → {b[i]} of {n}' if n else '–')
    add(lines,name,*values,f'{a[4]} → {b[4]}',f'{a[5]} → {b[5]}')
for group in (list(fixtures)[:18],list(fixtures)[18:]):
    for data in (before,after):
        print(len(group),totals([r for name in group for r in data[name]]))
for i,label in enumerate(('Cold ms','Warm ms','Peak process-tree PSS MiB','Maximum processes')):
    lines.extend(['', '## '+label, '', 'Median in bold followed by the three rounds. Warm rounds contain 20 timed calls. '
        'The [range rule](../head-to-head/CRITERIA.md) classifies the new run relative to the old one.'])
    table(lines,['Page','Before','After','Result'])
    verdicts = Counter()
    for name in fixtures:
        x,y = ([resources(r)[i] for r in data[name]] for data in (before,after))
        verdict = compare(y,x)
        verdicts[verdict] += 1
        add(lines,name,distribution(x),distribution(y),verdict)
        if verdict in ('win','loss'):
            print(label,name,verdict,median(x),median(y))
    print(label,verdicts)
with output.open('x',encoding='utf-8',newline=chr(10)) as stream:
    print(chr(10).join(lines),file=stream)
