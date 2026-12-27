"""Independent run coverage checks, plus post hoc table sensitivity."""
import json
import re
import sys
from collections import Counter
from pathlib import Path
from statistics import median

import psutil

sys.path.insert(0,str(Path.cwd()))
from benchmarks.compatibility.fixtures import cases, HELD_OUT
from benchmarks.head_to_head.scoring import evaluate

out=Path(__file__).resolve().parent
fixtures={c['id']:c for c in cases()+json.loads(HELD_OUT.read_bytes())}
rows=[json.loads(line) for line in (out/'matrix/results.jsonl').open('rb')]
assert len(rows)==len({(r['round'],r['id'],r['engine']) for r in rows})==252
assert all(len({r['url'] for r in rows if r['id']==name})==1 for name in fixtures)
parents=set()
seen=set()
results={}
for engine in 'SBDJ':
 group=[r for r in rows if r['engine']==engine]
 assert len(group)==63
 stats=Counter()
 counts=Counter()
 observations=Counter()
 sensitivity=Counter()
 for row in group:
  case=fixtures[row['id']]
  assert not row['exit'] and not row['survivors'] and not row['wrapper_cgroup_left'] and not row.get('transport_failure')
  m=row['memory']
  p=m['peak']
  assert m['valid'] and p['complete'] and m['samples']>=21
  assert sum(item['pss_bytes'] for item in p['members'])==p['pss_bytes']>0
  seen.update(map(tuple,m['observed']))
  parents.add((p['members'][0]['pid'],p['members'][0]['created_at']))
  stats['PSS observations']+=m['samples']
  stats['incomplete']+=m['incomplete']
  counts[m['processes']]+=1
  req=row['requests']
  assert len(req)==21 and row['cold_ms']==req[0]['ms'] and median(x['ms'] for x in req[1:])==row['warm_ms']
  for i,r in enumerate(req):
   s=r['metrics']
   assert s and not s.get('action_error') and s['success']
   if engine in 'SB':
    assert r['raw']['engine']=={'S':'turbo','B':'fidelity'}[engine]
   else:
    assert row['handshake']['serverInfo']['version']=='0.2.9'
    assert row['url'] in r['raw']['navigate']['content'][0]['text']
    if case.get('table_cells'):
     altered=json.loads(json.dumps(r['raw']))
     text=altered['markdown']['content'][0]
     text['text']=re.sub(r'(?<=\|)\n\s*\n(?=\|)','\n',text['text'])
     v=evaluate(case,row['base'],engine,altered)
     sensitivity[sum(c['matched'] for c in v['table_cells'])]+=1
   label=('original' if 'rendering' in case else 'held')+(' warm' if i else ' cold')
   observations[label]+=1
   stats[label+' strings']+=len(case['must_appear'])-len(s['missing_strings'])
   stats[label+' exclusions']+=len(case['must_not_appear'])-len(s['leaked_strings'])
   stats[label+' actions']+=len(case['actions'])-len(s['missing_actions'])
   stats[label+' actual']+=s['actual_actions']
   stats[label+' cells']+=sum(cell['matched'] for cell in s['table_cells'])
 results[engine]={'attempts':observations,'counts':stats,'max_processes':counts,'post_hoc_blank_line_join_cells_per_table_fixture':sensitivity}
assert len(parents)==252
for pid,birth in seen:
 try:
  assert psutil.Process(pid).create_time()!=birth
 except psutil.NoSuchProcess:pass
results.update(observed_identities=len(seen),surviving_identities=0,fresh_parents=len(parents),load_1_min_range=[min(r['load'][0] for r in rows),max(r['load'][0] for r in rows)])
with (out/'audit.json').open('x') as stream:json.dump(results,stream,indent=2)
print(json.dumps(results))
