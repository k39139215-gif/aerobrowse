"""Supplemental observer diagnostic; never an acceptance or performance run."""

import asyncio
import json
import math
import tempfile
import time
import tracemalloc
from pathlib import Path

import psutil

from benchmarks.phase2 import memory_gate as gate


async def main():
    output = Path(__file__).resolve().parent
    manifest = json.loads((output / "freeze.json").read_text())
    gate.verify_freeze(gate.ROOT, manifest)
    manager = gate.SessionManager(
        max_sessions=2,
        allow_networks=("127.0.0.1/32",),
        resource_limits=gate.ResourceLimits(processes=256),
    )
    assert manager.pool.enforced
    parent = psutil.Process()

    def counts():
        return {
            **gate.resource_counts(parent),
            "traced_current_bytes": tracemalloc.get_traced_memory()[0],
            "tracer_overhead_bytes": tracemalloc.get_tracemalloc_memory(),
            "active_sessions": manager.active_sessions,
        }

    tracemalloc.start(1)
    try:
        with (
            tempfile.TemporaryDirectory(prefix="aero-snapshot-probe-") as temporary,
            (output / "snapshot-probe-timed.jsonl").open("x") as stream,
            gate.Fixture() as url,
        ):
            directory = Path(temporary)
            start = time.monotonic()
            gate.diagnostic(stream, directory, 0, time.monotonic() - start)
            for _ in range(5):
                await gate.cycle(manager, url)
            for index in range(1, 9):
                scheduled = math.ceil(time.monotonic() - start)
                await asyncio.sleep(max(0, start + scheduled - time.monotonic()))
                before = counts()
                assert before["processes"] == before["active_sessions"] == 0
                gate.diagnostic(stream, directory, scheduled, time.monotonic() - start)
                after = counts()
                snapshot = directory / f"allocation-{scheduled:04d}.snapshot"
                gate.write_row(
                    stream,
                    {
                        "kind": "snapshot_effect",
                        "index": index,
                        "elapsed_seconds": time.monotonic() - start,
                        "before": before,
                        "after": after,
                        "rss_change_bytes": after["parent_rss_bytes"] - before["parent_rss_bytes"],
                        "snapshot_bytes": snapshot.stat().st_size,
                        "snapshot_sha256": gate.sha256(snapshot),
                    },
                )
    finally:
        await manager.close_all()
        tracemalloc.stop()
    gate.verify_freeze(gate.ROOT, manifest)
    print(json.dumps({"diagnostic_only": True, "workload_cycles": 5, "idle_snapshot_calls": 8, "source_unchanged": True}))


asyncio.run(main())
