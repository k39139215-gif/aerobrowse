"""30-minute minimum real browser worker lifecycle and actions, with raw cleanup receipts."""

import argparse
import asyncio
import json
import os
import platform
import time
from collections import deque
from itertools import pairwise
from pathlib import Path
from typing import Any

import psutil

from aerobrowse.benchmark import write_receipt
from aerobrowse.runtime import ResourceLimits
from aerobrowse.sessions import SessionManager
from benchmarks.phase2.run import Fixture
from benchmarks.provenance import source_metadata


def resource_counts(parent):
    return {
        "parent_rss_bytes": parent.memory_info().rss,
        "threads": parent.num_threads(),
        "processes": len(parent.children(recursive=True)),
        "fds": parent.num_fds() if hasattr(parent, "num_fds") else parent.num_handles(),
    }


def growth_violations(rows):
    """Six consecutive nondecreasing samples with at least three increases fail."""
    if len(rows) < 6:
        return []
    window = rows[-6:]
    return [
        metric
        for metric in ("parent_rss_bytes", "threads", "processes", "fds")
        if all(b[metric] >= a[metric] for a, b in pairwise(window))
        and sum(b[metric] > a[metric] for a, b in pairwise(window)) >= 3
    ]


class SoakHistory:
    """Keep only the comparison window; complete samples are streamed to disk."""

    def __init__(self):
        self.window: deque[dict[str, Any]] = deque(maxlen=6)
        self.iterations = 0
        self.first_rss = self.last_rss = self.max_rss = 0
        self.minutes: deque[int] = deque(maxlen=6)
        self.minute: int | None = None
        self.minute_min: int | None = None

    def record(self, row):
        self.iterations += 1
        self.last_rss = row["parent_rss_bytes"]
        if self.iterations == 1:
            self.first_rss = self.last_rss
        self.max_rss = max(self.max_rss, self.last_rss)
        if self.iterations > 5:
            self.window.append(row)
        minute = int(row["elapsed_seconds"] // 60)
        if minute < 2:
            return
        if self.minute != minute:
            if self.minute_min is not None:
                self.minutes.append(self.minute_min)
            self.minute, self.minute_min = minute, self.last_rss
        else:
            self.minute_min = (
                min(self.minute_min, self.last_rss)
                if self.minute_min is not None
                else self.last_rss
            )

    def violations(self):
        found = [
            v for v in growth_violations(list(self.window)) if v != "parent_rss_bytes"
        ]
        values = list(self.minutes)
        if (
            len(values) == 6
            and all(b >= a for a, b in pairwise(values))
            and sum(b > a for a, b in pairwise(values)) >= 3
        ):
            found.append("parent_rss_bytes")
        return found


async def run(seconds, raw_path):
    manager = SessionManager(
        max_sessions=2,
        allow_networks=("127.0.0.1/32",),
        resource_limits=ResourceLimits(processes=256),
    )
    if not manager.pool.enforced:
        raise RuntimeError("Soak requires real kernel resource controls")
    parent = psutil.Process()
    start = time.monotonic()
    history = SoakHistory()
    sample_count = 0
    growth_failures = set()
    provenance = source_metadata()
    stop = asyncio.Event()
    with raw_path.open("x", encoding="utf-8") as raw, Fixture() as url:

        def record(row):
            raw.write(json.dumps(row) + "\n")
            raw.flush()

        async def monitor():
            nonlocal sample_count
            while not stop.is_set():
                row = {
                    "kind": "sample",
                    "elapsed_seconds": time.monotonic() - start,
                    **resource_counts(parent),
                }
                sample_count += 1
                record(row)
                try:
                    await asyncio.wait_for(stop.wait(), 10)
                except TimeoutError:
                    pass

        sampling = asyncio.create_task(monitor())
        try:
            while time.monotonic() - start < seconds:
                sid = await manager.create("soak-owner")
                snapshot = await manager.call(
                    "soak-owner", sid, "navigate", url, force_fidelity=True
                )
                assert snapshot.get("success"), snapshot
                aid = next(a["id"] for a in snapshot["actions"] if a["label"] == "Name")
                snapshot = await manager.call(
                    "soak-owner", sid, "fill", aid, "Ada", snapshot["generation"]
                )
                assert snapshot.get("success"), snapshot
                aid = next(
                    a["id"] for a in snapshot["actions"] if a["label"] == "Update"
                )
                snapshot = await manager.call(
                    "soak-owner", sid, "click", aid, snapshot["generation"]
                )
                assert snapshot.get("success"), snapshot
                assert "Updated" in snapshot["markdown"]
                closed = await manager.close("soak-owner", sid)
                assert closed.get("success"), closed
                deadline = time.monotonic() + 3
                descendants = parent.children(recursive=True)
                while descendants and time.monotonic() < deadline:
                    await asyncio.sleep(0.05)
                    descendants = parent.children(recursive=True)
                assert not descendants, [(p.pid, p.name()) for p in descendants]
                assert manager.active_sessions == 0
                row = {
                    "kind": "cleanup",
                    "elapsed_seconds": time.monotonic() - start,
                    "iteration": history.iterations + 1,
                    **resource_counts(parent),
                    "active_sessions": manager.active_sessions,
                    "descendants_after_cleanup": len(descendants),
                    "success": True,
                }
                history.record(row)
                record(row)
                # Exclude five initialization cycles; compare equivalent post-cleanup states.
                violations = history.violations()
                growth_failures.update(violations)
                if history.iterations % 10 == 0:
                    print(json.dumps(row), flush=True)
        finally:
            try:
                await manager.close_all()
            finally:
                stop.set()
                await sampling
    return {
        "duration_seconds": time.monotonic() - start,
        "iterations": history.iterations,
        "run_kind": "full" if seconds >= 1800 else "shortened",
        "thirty_minute_gate_closed": seconds >= 1800 and not growth_failures,
        "success": not growth_failures,
        "growth_violations": sorted(growth_failures),
        **provenance,
        "sampling_interval_seconds": 10,
        "sample_count": sample_count,
        "growth_rule": "Six nondecreasing values with three increases fail: cleanup counts after five cycles; RSS minute minima after two warmup minutes. All violations are retained until exit.",
        "raw_path": str(raw_path),
        "max_parent_rss_bytes": history.max_rss,
        "first_parent_rss_bytes": history.first_rss,
        "last_parent_rss_bytes": history.last_rss,
        "orphan_processes": 0,
        "permanently_occupied_slots": 0,
        "configuration": {
            "requested_seconds": seconds,
            "max_sessions": 2,
            "session_task_limit": 256,
            "aggregate_task_limit": 256,
        },
        "limitations": [
            "single owned synthetic fixture and sequential lifecycle; not adversarial infinite allocation",
            "parent RSS/thread/process/fd counts sampled every 10 seconds and after cleanup; not peak memory",
            "boundedness measured over this duration only; not a proof for indefinite operation",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=1800)
    parser.add_argument(
        "--shortened",
        action="store_true",
        help="Allow a labelled validation run below 30 minutes; does not close the soak gate",
    )
    parser.add_argument("--output", default="evidence/phase2/soak.json")
    args = parser.parse_args()
    if args.seconds <= 0 or (args.seconds < 1800 and not args.shortened):
        parser.error("release evidence requires at least 1800 seconds")
    raw = Path(args.output).with_suffix(".jsonl")
    if raw.parent.resolve() != Path("evidence/phase2").resolve():
        parser.error("output must be in evidence/phase2")
    result = asyncio.run(run(args.seconds, raw))
    result.update(
        platform=platform.platform(),
        python=platform.python_version(),
        pid=os.getpid(),
    )
    print(write_receipt(args.output, result))
    if not result["success"]:
        raise SystemExit("Soak failed: sustained resource growth; see receipt")


if __name__ == "__main__":
    main()
