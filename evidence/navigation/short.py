"""Observe a shortened composed workload outside its cgroup."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from benchmarks.phase2.snapshot_observer import observe

folder = Path(sys.argv[1]).resolve()
output = folder / 'shortened'
command = [
    'bash', 'scripts/run-portable-linux.sh', '--', sys.executable, '-m',
    'benchmarks.phase2.memory_gate', 'run', 'workload', str(folder / 'freeze.json'),
    str(output), '--no-allocations', '--composed', '--shortened',
    '--warmup', '30', '--seconds', '120',
]
with subprocess.Popen(command, stdout=subprocess.PIPE, bufsize=0) as process:
    observe(process, output)
    raise SystemExit(process.wait(timeout=30))
