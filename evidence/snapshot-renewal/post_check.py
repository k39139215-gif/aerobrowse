import json
import time
from pathlib import Path
import psutil

folder = Path(__file__).resolve().parent
peaks = [json.loads(line)['peak'] for line in (folder/'workload/pss.jsonl').read_text().splitlines()]
identities = {(v['pid'],v['created_at']) for r in peaks for v in r['members']}
remaining = [p.pid for p in psutil.process_iter() if (p.pid,p.create_time()) in identities]
roots = sorted(p.name for p in Path('/sys/fs/cgroup').glob('aerobrowse-portable-check-*'))
result = {'checked_at':time.time(), 'observed_process_identities':len(identities), 'still_present':remaining,'runner_cgroups':roots}
print(json.dumps(result))
with (folder/'post-run-process-check.json').open('x') as stream:
    json.dump(result,stream,indent=2)
