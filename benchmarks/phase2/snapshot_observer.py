"""Sample complete PSS sums outside the isolated memory-gate process tree."""

import argparse
import json
import select
import statistics
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import psutil

from benchmarks.compatibility.metrics import process_tree_memory


def valid_cycle(row):
    peak = row["peak"]
    if not peak or not peak["complete"] or not row["live_samples"]:
        return False
    members = peak["members"]
    return (
        not (
            row["errors"].keys()
            - {
                "NoSuchProcess",
                "ProcessLookupError",
                "FileNotFoundError",
                "ZombieProcess",
            }
        )
        and len(members) == peak["processes"] > 1
        and len({p["pid"] for p in members}) == len(members)
        and members[0]["pid"] == row["pid"]
        and all(
            peak[k] == sum(p[k] for p in members) > 0
            for k in ("pss_bytes", "rss_bytes")
        )
    )


def assess_pss(rows, cycles):
    valid = [row for row in rows if valid_cycle(row)]
    peaks = [row["peak"]["pss_bytes"] for row in valid]
    return {
        "pss_coverage": cycles > 0
        and len(valid) == len(rows) == cycles
        and all(r["iteration"] == i for i, r in enumerate(rows, 1)),
        "pss_valid_cycles": len(peaks),
        "pss_median_bytes": statistics.median(peaks) if peaks else None,
        "pss_max_bytes": max(peaks, default=None),
    }


def sample(row, phase, start):
    row["samples"] += 1
    try:
        point = process_tree_memory(row["pid"])
    except (OSError, psutil.Error) as exc:
        row["errors"][type(exc).__name__] += 1
        row["incomplete"] += 1
        return
    if not point["complete"]:
        row["incomplete"] += 1
        row["errors"].update(e["error"] for e in point["errors"])
    elif point["processes"] > 1:
        if phase in {"navigate", "fill", "click"}:
            row["live_samples"] += 1
        if row["peak"] is None or point["pss_bytes"] > row["peak"]["pss_bytes"]:
            row["peak"] = {
                **point,
                "phase": phase,
                "elapsed_seconds": time.monotonic() - start,
            }


def observe(process, output):
    # The wrapper owns cgroups and launches one unprivileged workload child.
    stream = process.stdout
    row = None
    start = 0.0
    while True:
        if not select.select([stream], [], [], 0.1)[0]:
            if row is not None:
                sample(row, "active", start)
            continue
        line = stream.readline()
        if not line:
            return
        event = json.loads(line)
        if "phase" not in event:
            print(line.decode().strip(), flush=True)
            continue
        phase = event["phase"]
        if phase == "start":
            if row is not None or psutil.Process(event["pid"]).ppid() != process.pid:
                raise RuntimeError("Unexpected workload parent or overlapping cycles")
            start = event["start"]
            row = {
                "iteration": event["iteration"],
                "pid": event["pid"],
                "peak": None,
                "samples": 0,
                "incomplete": 0,
                "errors": Counter(),
                "live_samples": 0,
            }
        if (
            row is None
            or row["iteration"] != event["iteration"]
            or row["pid"] != event["pid"]
        ):
            raise RuntimeError("Unexpected cycle boundary")
        if phase == "closed":
            with (output / "pss.jsonl").open("a", encoding="utf-8") as target:
                target.write(json.dumps(row) + "\n")
            row = None
        else:
            sample(row, phase, start)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    command = [
        "bash",
        "scripts/run-portable-linux.sh",
        "--",
        sys.executable,
        "-m",
        "benchmarks.phase2.memory_gate",
        "run",
        "workload",
        str(args.manifest),
        str(args.output),
        "--no-allocations",
        "--composed",
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE, bufsize=0) as process:
        observe(process, args.output)
        return process.wait(timeout=30)


if __name__ == "__main__":
    raise SystemExit(main())
