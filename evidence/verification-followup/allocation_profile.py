"""Separate Python allocation profile. Never used as a latency observation."""

import gc
import json
import os
import subprocess
import sys
import tracemalloc
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def child(url):
    tracemalloc.start(15)
    import psutil

    from aerobrowse.engine import AeroBrowser
    from aerobrowse.security import NetworkPolicy

    records = []

    def capture(label):
        gc.collect()
        current, peak = tracemalloc.get_traced_memory()
        snapshot = tracemalloc.take_snapshot()
        records.append(
            {
                "stage": label,
                "python_current_bytes": current,
                "python_peak_bytes": peak,
                "tracer_overhead_bytes": tracemalloc.get_tracemalloc_memory(),
                "top_filenames": [
                    {
                        "file": str(item.traceback[0].filename),
                        "bytes": item.size,
                        "allocations": item.count,
                    }
                    for item in snapshot.statistics("filename")[:35]
                ],
            }
        )

    capture("after_engine_import")
    with AeroBrowser(
        "fidelity", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        for index in range(21):
            page = browser.fetch(url)
            assert page["success"] and "Contact form" in page["markdown"]
            assert "HIDDEN_SECRET" not in json.dumps(page)
            if index == 0:
                capture("after_first_fetch")
        capture("after_21_fetches")
    assert not psutil.Process().children(recursive=True)
    capture("after_close")
    print(
        json.dumps(
            {
                "scope": "Python allocations only, direct-engine parent, forms-ssr",
                "verified_requests": 21,
                "remaining_children": 0,
                "stages": records,
            }
        ),
        flush=True,
    )


def run(output):
    from benchmarks.compatibility.fixtures import fixture_servers

    output.mkdir()
    with fixture_servers() as base:
        result = subprocess.run(
            [
                "bash",
                str(ROOT / "scripts/run-portable-linux.sh"),
                "--",
                sys.executable,
                str(HERE / "allocation_profile.py"),
                "child",
                base + "/forms-ssr",
            ],
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
            capture_output=True,
            timeout=180,
            check=False,
        )
    (output / "stderr.txt").write_bytes(result.stderr)
    assert result.returncode == 0, result.stderr.decode()[-3000:]
    data = json.loads(result.stdout)
    assert data["verified_requests"] == 21 and data["remaining_children"] == 0
    (output / "allocations.json").write_bytes(result.stdout)
    print(json.dumps(data, indent=2), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "child":
        child(sys.argv[2])
    else:
        run(Path(sys.argv[1]).resolve())
