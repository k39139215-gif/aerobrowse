"""Observe the native process through browser create/action/close cycles."""

import argparse
import json
import threading
import time
from pathlib import Path

import psutil

from benchmarks.compatibility.native import NativeSession
from benchmarks.head_to_head.runner import Monitor
from benchmarks.phase2.allocation_profile import (
    independent_encoding,
    sha256,
    source_receipt,
)
from benchmarks.phase2.memory_gate import (
    COMPOSED_PAGES,
    check_composed,
    covered,
)
from benchmarks.phase2.memory_gate import (
    assess as assess_rss,
)
from benchmarks.phase2.run import Fixture
from benchmarks.phase2.soak import resource_counts

ROOT = Path(__file__).resolve().parents[2]


def assess(cleanups, samples):
    result = assess_rss(cleanups)
    if not covered(samples, 10):
        result["violations"].append("scheduled_samples")
    return {**result, "success": not result["violations"]}


def verify_snapshot(page):
    if page.get("success") is not True or not isinstance(page.get("markdown"), str):
        raise ValueError({"native_snapshot_failed": page})
    expected = len(
        independent_encoding().encode(page["markdown"], disallowed_special=())
    )
    if page.get("extracted_tokens") != expected:
        raise ValueError("Native exact Markdown token mismatch")
    return expected


def write(stream, row):
    stream.write(json.dumps(row) + "\n")
    stream.flush()


def living(identities):
    alive = []
    for pid, birth in identities:
        try:
            if psutil.Process(pid).create_time() == birth:
                alive.append({"pid": pid, "created_at": birth})
        except psutil.NoSuchProcess:
            pass
    return alive


def native_process(peer):
    candidates = [
        child
        for child in psutil.Process(peer.process.pid).children(recursive=True)
        if "native-session" in child.cmdline()
    ]
    if len(candidates) != 1:
        raise RuntimeError("Native process identity is ambiguous")
    return candidates[0]


def run(binary, chromium, manifest, output, warmup, seconds):
    if output.resolve().is_relative_to(ROOT):
        raise ValueError("Native observations require external output")
    output.mkdir()
    frozen = json.loads(manifest.read_text())
    source_start = source_receipt(ROOT, frozen)
    binary_hash = sha256(binary)
    (output / "freeze.json").write_text(json.dumps(frozen, indent=2))
    peer = NativeSession(binary, chromium, output)
    stop = threading.Event()
    samples, cleanups, peaks, errors = [], [], [], []
    identities = set()
    tokens = cycles = 0
    error = None
    schedule = None
    total = warmup + seconds
    started = time.monotonic()
    with (
        (output / "operations.jsonl").open("x") as operations,
        (output / "samples.jsonl").open("x") as raw,
        Fixture(COMPOSED_PAGES) as url,
    ):
        try:
            prime = peer.call("navigate", url=url)
            verify_snapshot(prime)
            tokens += 1
            parent = native_process(peer)
            identities.add((parent.pid, parent.create_time()))
            if peer.call("close").get("success") is not True:
                raise RuntimeError("Native prime close failed")
            write(operations, {"iteration": 0, "calls": peer.calls})
            peer.calls = []
            started = time.monotonic()

            def scheduled():
                try:
                    for tick in range(0, total + 1, 10):
                        if stop.wait(max(0, started + tick - time.monotonic())):
                            return
                        elapsed = time.monotonic() - started
                        row = {
                            "kind": "sample",
                            "scheduled_seconds": tick,
                            "elapsed_seconds": elapsed,
                            "lateness_seconds": elapsed - tick,
                            **resource_counts(parent),
                        }
                        samples.append(row)
                        with (output / "scheduled.jsonl").open("a") as target:
                            write(target, row)
                except (OSError, ValueError, psutil.Error) as exc:
                    errors.append({"type": type(exc).__name__, "message": str(exc)})
                    stop.set()

            schedule = threading.Thread(target=scheduled, daemon=True)
            schedule.start()
            while time.monotonic() - started < total:
                if errors:
                    raise RuntimeError(errors)
                monitor = Monitor(parent.pid)
                observer = threading.Thread(target=monitor.sample, daemon=True)
                observer.start()
                try:
                    page = peer.call("navigate", url=url)
                    verify_snapshot(page)
                    deadline = time.monotonic() + 10
                    while (
                        "Inside child document" not in page.get("markdown", "")
                        and time.monotonic() < deadline
                    ):
                        time.sleep(0.05)
                        page = peer.call("snapshot")
                        verify_snapshot(page)
                    check_composed(page)
                    monitor.observe(cycles)
                    page = peer.action(page, "Name", "fill", value="Ada")
                    verify_snapshot(page)
                    monitor.observe(cycles)
                    page = peer.action(page, "Update", "click")
                    if "Updated" not in page.get("markdown", ""):
                        raise RuntimeError("Native action did not update the fixture")
                    check_composed(page)
                    monitor.observe(cycles)
                    if peer.call("close").get("success") is not True:
                        raise RuntimeError("Native close failed")
                finally:
                    monitor.stop.set()
                    observer.join(timeout=5)
                if observer.is_alive():
                    raise RuntimeError("Native PSS observer did not stop")
                receipt = monitor.receipt()
                if not receipt["valid"]:
                    raise RuntimeError("Native complete PSS coverage missing")
                identities.update(monitor.seen)
                for call in peer.calls:
                    response = call["response"]
                    if response.get("success") and "markdown" in response:
                        verify_snapshot(response)
                        tokens += 1
                cycles += 1
                cleanup = {
                    "kind": "cleanup",
                    "iteration": cycles,
                    "elapsed_seconds": time.monotonic() - started,
                    **resource_counts(parent),
                    "active_sessions": 0,
                }
                if cleanup["processes"]:
                    raise RuntimeError({"native_children_after_close": cleanup})
                write(operations, {"iteration": cycles, "calls": peer.calls})
                peer.calls = []
                cleanups.append(cleanup)
                peaks.append(receipt)
                write(raw, cleanup)
                with (output / "pss.jsonl").open("a") as target:
                    write(target, {"iteration": cycles, **receipt})
                if cycles % 30 == 0:
                    print(json.dumps(cleanup), flush=True)
            schedule.join(timeout=15)
            if schedule.is_alive() or errors:
                raise RuntimeError({"scheduled_observation": errors})
        except (
            OSError,
            ValueError,
            RuntimeError,
            AssertionError,
            KeyError,
            StopIteration,
            psutil.Error,
        ) as exc:
            error = {"type": type(exc).__name__, "message": str(exc)}
            write(
                operations,
                {"iteration": cycles + 1, "calls": peer.calls, "error": error},
            )
        finally:
            stop.set()
            if schedule is not None:
                schedule.join(timeout=5)
            cleanup = peer.close()
            identities.update(peer.identities)
    source_end = source_receipt(ROOT, frozen)
    if binary_hash != sha256(binary):
        raise RuntimeError("Native binary changed during collection")
    assessment = assess(cleanups, samples)
    survivors = living(identities)
    complete = all(p["valid"] for p in peaks) and len(peaks) == cycles > 0
    summary = {
        "success": assessment["success"]
        and complete
        and error is None
        and not survivors
        and cleanup["exit"] == 0
        and not cleanup["survivors"]
        and not cleanup["cgroup_left"],
        "warmup_seconds": warmup,
        "measurement_seconds": seconds,
        "elapsed_seconds": time.monotonic() - started,
        "cycles": cycles,
        "snapshots_token_verified": tokens,
        "error": error,
        "assessment": assessment,
        "complete_pss_cycles": sum(p["valid"] for p in peaks),
        "source_start": source_start,
        "source_end": source_end,
        "binary": str(binary),
        "binary_sha256": binary_hash,
        "cleanup": cleanup,
        "observed_identities": [
            {"pid": pid, "created_at": birth} for pid, birth in sorted(identities)
        ],
        "survivors": survivors,
    }
    (output / "summary.json").write_text(json.dumps(summary, indent=2))
    print(
        json.dumps({k: v for k, v in summary.items() if k != "observed_identities"}),
        flush=True,
    )
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("chromium", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--warmup", type=int, default=300)
    parser.add_argument("--seconds", type=int, default=1800)
    args = parser.parse_args()
    summary = run(
        args.binary,
        args.chromium,
        args.manifest,
        args.output,
        args.warmup,
        args.seconds,
    )
    raise SystemExit(0 if summary["success"] else 1)


if __name__ == "__main__":
    main()
