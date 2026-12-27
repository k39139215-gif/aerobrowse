"""Compare two installed embedding hosts on startup, idle PSS and bytes."""

import hashlib
import json
import os
import select
import subprocess
import time
from pathlib import Path
from statistics import median

import psutil

RUN = Path("/var/tmp/aero-engine-spike-20261216")
ROOT = Path(__file__).resolve().parents[2]
COMMANDS = {
    "quickjs": [str(RUN / "quickjs-probe")],
    "v8-node": [
        "/usr/bin/node",
        "-e",
        "console.log(6 * 7); process.stdin.resume(); process.stdin.once('data',()=>process.stdin.pause());",
    ],
}


def binaries(command):
    executable = Path(command[0]).resolve()
    linked = subprocess.check_output(["ldd", str(executable)], text=True)
    paths = {executable}
    for line in linked.splitlines():
        for part in line.split():
            if part.startswith("/") and Path(part).is_file():
                paths.add(Path(part).resolve())
    return [
        {
            "path": str(p),
            "bytes": p.stat().st_size,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
        }
        for p in sorted(paths)
    ]


def run():
    rows = []
    for round_number in range(1, 6):
        for engine in (
            ("quickjs", "v8-node") if round_number % 2 else ("v8-node", "quickjs")
        ):
            start = time.perf_counter_ns()
            process = subprocess.Popen(
                [
                    "bash",
                    str(ROOT / "scripts/run-portable-linux.sh"),
                    "--",
                    *COMMANDS[engine],
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            assert select.select([process.stdout], [], [], 20)[0]
            assert process.stdout.readline().strip() == b"42"
            startup_ms = (time.perf_counter_ns() - start) / 1e6
            memory = []
            for _ in range(3):
                time.sleep(0.05)
                members = [
                    psutil.Process(process.pid),
                    *psutil.Process(process.pid).children(recursive=True),
                ]
                observed = []
                for member in members:
                    observed.append(
                        {
                            "pid": member.pid,
                            "name": member.name(),
                            "exe": member.exe(),
                            "pss": member.memory_full_info().pss,
                        }
                    )
                memory.append(observed)
            process.stdin.write(b"x" + bytes([10]))
            process.stdin.flush()
            process.communicate(timeout=10)
            assert process.returncode == 0
            assert not Path(
                f"/sys/fs/cgroup/aerobrowse-portable-check-{process.pid}"
            ).exists()
            rows.append(
                {
                    "round": round_number,
                    "engine": engine,
                    "startup_ms_including_wrapper": startup_ms,
                    "idle_tree_pss": [
                        sum(p["pss"] for p in sample) for sample in memory
                    ],
                    "samples": memory,
                    "exit": 0,
                    "verified_arithmetic": 42,
                    "load": os.getloadavg(),
                }
            )
    result = {
        "cpu_count": os.cpu_count(),
        "python": os.sys.version,
        "node_versions": json.loads(
            subprocess.check_output(
                ["/usr/bin/node", "-p", "JSON.stringify(process.versions)"], text=True
            )
        ),
        "quickjs": "2026-06-04",
        "runs": rows,
        "errors": 0,
        "binaries": {name: binaries(command) for name, command in COMMANDS.items()},
        "summaries": {},
    }
    for engine in COMMANDS:
        group = [r for r in rows if r["engine"] == engine]
        start = [r["startup_ms_including_wrapper"] for r in group]
        pss = [median(r["idle_tree_pss"]) for r in group]
        result["summaries"][engine] = {
            "startup_ms": {
                "median": median(start),
                "minimum": min(start),
                "maximum": max(start),
            },
            "idle_tree_pss_bytes": {
                "median": median(pss),
                "minimum": min(pss),
                "maximum": max(pss),
            },
            "executable_and_linked_bytes": sum(
                p["bytes"] for p in result["binaries"][engine]
            ),
        }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    run()
