"""Registered control/workload memory experiment; never changes product limits."""

import argparse
import asyncio
import gc
import hashlib
import json
import platform
import statistics
import subprocess
import time
import tracemalloc
from datetime import UTC, datetime
from pathlib import Path

import psutil

from aerobrowse.errors import AeroError
from aerobrowse.runtime import ResourceLimits
from aerobrowse.sessions import SessionManager
from benchmarks.phase2.run import HTML, Fixture
from benchmarks.phase2.soak import resource_counts
from benchmarks.provenance import source_metadata

ROOT = Path(__file__).resolve().parents[2]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def output_directory(root, output):
    output = output.resolve()
    if output.is_relative_to(root.resolve()):
        raise ValueError("Run output must be outside the frozen checkout")
    output.mkdir(parents=True, exist_ok=False)
    return output


def verify_freeze(root, manifest):
    for name, digest in manifest["files"].items():
        path = root / name
        if not path.is_file() or sha256(path) != digest:
            raise RuntimeError(f"Frozen file changed: {name}")


def freeze(output):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=30)

    if git("status", "--porcelain=v1").strip():
        raise RuntimeError("Freeze requires a clean git status")
    names = git("ls-files", "-z").decode().strip("\0").split("\0")
    manifest = {
        **source_metadata(ROOT),
        "commit": git("rev-parse", "HEAD").decode().strip(),
        "git_status": "clean",
        "created_at": datetime.now(UTC).isoformat(),
        "files": {name: sha256(ROOT / name) for name in names},
    }
    if output.resolve().is_relative_to(ROOT):
        raise ValueError("Manifest must be outside the frozen checkout")
    with output.open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2)
    print(json.dumps({k: v for k, v in manifest.items() if k != "files"}))


def assess(rows, warmup=300, measured_seconds=1800):
    cleanup = [
        r
        for r in rows
        if r["kind"] == "cleanup"
        and warmup <= r["elapsed_seconds"] < warmup + measured_seconds
    ]
    bins: dict[int, list[int]] = {}
    for row in cleanup:
        minute = int((row["elapsed_seconds"] - warmup) // 60)
        bins.setdefault(minute, []).append(row["parent_rss_bytes"])
    violations = []
    if measured_seconds < 1800:
        violations.append("shortened")
    if set(bins) != set(range(30)):
        violations.append("missing_minutes")
    if not cleanup or 0 not in bins:
        return {"violations": violations + ["missing_baseline"]}
    baseline = statistics.median(bins[0])
    minima = [min(bins[m]) for m in sorted(bins)]
    last = minima[-15:]
    slopes = [
        (b - a) / (j - i)
        for i, a in enumerate(last)
        for j, b in enumerate(last)
        if j > i
    ]
    concordance = sum((v > 0) - (v < 0) for v in slopes) / len(slopes) if slopes else 0
    slope = statistics.median(slopes) if slopes else 0
    growth = (max(minima) - baseline) / baseline * 100
    if max(minima) - baseline > baseline * 0.02:
        violations.append("rss_magnitude")
    if concordance >= 0.6 and slope * 30 > baseline * 0.01:
        violations.append("rss_trend")
    for metric in ("threads", "fds", "processes", "active_sessions"):
        expected = (
            0 if metric in {"processes", "active_sessions"} else cleanup[0][metric]
        )
        if any(r[metric] != expected for r in cleanup):
            violations.append(metric)
    return {
        "violations": violations,
        "warmed_rss_bytes": baseline,
        "minute_minima_bytes": minima,
        "max_growth_percent": growth,
        "last_growth_bytes": minima[-1] - baseline,
        "last_growth_percent": (minima[-1] - baseline) / baseline * 100,
        "slope_bytes_per_minute": slope,
        "concordance": concordance,
        "projected_30_minute_growth_percent": slope * 30 / baseline * 100,
        "cleanup_counts": {
            m: sorted({r[m] for r in cleanup})
            for m in ("threads", "processes", "fds", "active_sessions")
        },
        "cleanup_samples": len(cleanup),
        "historical_monotonic_windows": [
            i
            for i in range(len(minima) - 5)
            if all(b >= a for a, b in zip(minima[i : i + 5], minima[i + 1 : i + 6]))
            and sum(b > a for a, b in zip(minima[i : i + 5], minima[i + 1 : i + 6]))
            >= 3
        ],
    }


def write_row(stream, row):
    stream.write(json.dumps(row) + "\n")
    stream.flush()


def covered(rows, interval):
    return [r["scheduled_seconds"] for r in rows] == list(
        range(0, 2101, interval)
    ) and all(0 <= r["lateness_seconds"] <= 30 for r in rows)


def diagnostic(stream, output, scheduled, elapsed):
    current, peak = tracemalloc.get_traced_memory()
    name = f"allocation-{scheduled:04d}.snapshot"
    snapshot = tracemalloc.take_snapshot()
    snapshot.dump(str(output / name))
    del snapshot
    write_row(
        stream,
        {
            "kind": "diagnostic",
            "scheduled_seconds": scheduled,
            "elapsed_seconds": elapsed,
            "lateness_seconds": elapsed - scheduled,
            "snapshot": name,
            "traced_current_bytes": current,
            "traced_peak_bytes": peak,
            "tracer_overhead_bytes": tracemalloc.get_tracemalloc_memory(),
            "gc_counts": gc.get_count(),
            "gc_thresholds": gc.get_threshold(),
            "gc_stats": gc.get_stats(),
        },
    )


def tree_memory(parent):
    row = resource_counts(parent)
    total = row["parent_rss_bytes"]
    incomplete = denied = 0
    children = parent.children(recursive=True)
    for child in children:
        try:
            total += child.memory_info().rss
        except psutil.NoSuchProcess:
            incomplete += 1
        except psutil.AccessDenied:
            incomplete += 1
            denied += 1
    return {
        **row,
        "processes": len(children),
        "tree_rss_bytes": total,
        "incomplete_reads": incomplete,
        "denied_reads": denied,
    }


COMPOSED_PAGES = {
    "/": HTML.replace(
        "</body>",
        """<iframe src="/child"></iframe>
        <div><template shadowrootmode="open"><p>Inside shadow tree</p>
        <button>Shadow control</button><span hidden>SHADOW_PRIVATE</span>
        </template></div></body>""",
    ),
    "/child": """<p>Inside child document</p><button>Frame control</button>
        <button hidden>FRAME_PRIVATE</button>""",
}


def check_composed(page):
    labels = {a["label"] for a in page["actions"] if a["executable"]}
    if not {"Frame control", "Shadow control"} <= labels or not all(
        text in page["markdown"]
        for text in ("Inside shadow tree", "Inside child document")
    ):
        raise RuntimeError("Missing nested snapshot content or controls")
    if any(
        secret in json.dumps(page) for secret in ("SHADOW_PRIVATE", "FRAME_PRIVATE")
    ):
        raise RuntimeError("Hidden content in nested snapshot")


async def cycle(manager, url, observe=None, composed=False):
    sid = await manager.create("memory-soak")
    page = await manager.call("memory-soak", sid, "navigate", url, force_fidelity=True)
    assert page.get("success"), page
    if composed:
        # Navigation returns at DOMContentLoaded, before subframes necessarily load.
        deadline = time.monotonic() + 10
        while (
            "Inside child document" not in page["markdown"]
            and time.monotonic() < deadline
        ):
            await asyncio.sleep(0.05)
            page = await manager.call("memory-soak", sid, "snapshot")
            assert page.get("success"), page
        check_composed(page)
    if observe:
        observe("navigate")
    aid = next(a["id"] for a in page["actions"] if a["label"] == "Name")
    page = await manager.call(
        "memory-soak", sid, "fill", aid, "Ada", page["generation"]
    )
    assert page.get("success"), page
    if observe:
        observe("fill")
    aid = next(a["id"] for a in page["actions"] if a["label"] == "Update")
    page = await manager.call("memory-soak", sid, "click", aid, page["generation"])
    assert page.get("success") and "Updated" in page["markdown"], page
    if composed:
        check_composed(page)
    if observe:
        observe("click")
    closed = await manager.close("memory-soak", sid)
    assert closed.get("success"), closed


async def measured_cycle(manager, url, parent, start, iteration=None):
    peak = None
    samples = incomplete = denied = live = 0

    def signal(phase):
        if iteration is not None:
            print(
                json.dumps(
                    {
                        "pid": parent.pid,
                        "phase": phase,
                        "iteration": iteration,
                        "start": start,
                    }
                ),
                flush=True,
            )

    def observe(phase):
        nonlocal peak, samples, incomplete, denied, live
        if phase != "active":
            signal(phase)
        row = tree_memory(parent)
        samples += 1
        incomplete += row["incomplete_reads"]
        denied += row["denied_reads"]
        if row["incomplete_reads"]:
            return
        if phase in {"navigate", "fill", "click"} and row["processes"]:
            live += 1
        if peak is None or row["tree_rss_bytes"] > peak["tree_rss_bytes"]:
            peak = {
                **row,
                "phase": phase,
                "elapsed_seconds": time.monotonic() - start,
                "active_sessions": manager.active_sessions,
            }

    async def sample_tree():
        while True:
            observe("active")
            await asyncio.sleep(0.1)

    signal("start")
    sampling = asyncio.create_task(sample_tree())
    try:
        await cycle(manager, url, observe, composed=iteration is not None)
        signal("closed")
    finally:
        sampling.cancel()
        results = await asyncio.gather(sampling, return_exceptions=True)
    failure = results[0]
    if isinstance(failure, Exception):
        raise failure
    if not peak or not live or denied:
        raise RuntimeError("Incomplete live browser memory coverage")
    return {
        "kind": "busy_tree",
        **peak,
        "tree_samples": samples,
        "incomplete_reads_total": incomplete,
        "denied_reads_total": denied,
        "complete_live_samples": live,
    }


async def run(
    mode, manifest, output, warmup, seconds, allocations=True, composed=False
):
    if composed and allocations:
        raise ValueError("Composed workload requires --no-allocations")
    if tracemalloc.is_tracing():
        raise RuntimeError("Memory experiment requires tracing disabled at entry")
    verify_freeze(ROOT, manifest)
    manager = SessionManager(
        max_sessions=2,
        allow_networks=("127.0.0.1/32",),
        resource_limits=ResourceLimits(processes=256),
    )
    if not manager.pool.enforced:
        raise RuntimeError("Memory soak requires kernel resource controls")
    parent = psutil.Process()
    total = warmup + seconds
    iteration = 0
    error = None
    if allocations:
        tracemalloc.start(1)
    with (
        (output / "samples.jsonl").open("x", encoding="utf-8") as stream,
        Fixture(COMPOSED_PAGES if composed else None) as url,
    ):
        start = time.monotonic()

        async def monitor():
            tick, next_diagnostic = 0, 0
            while tick <= total:
                await asyncio.sleep(max(0, start + tick - time.monotonic()))
                elapsed = time.monotonic() - start
                write_row(
                    stream,
                    {
                        "kind": "sample",
                        "elapsed_seconds": elapsed,
                        "scheduled_seconds": tick,
                        "lateness_seconds": elapsed - tick,
                        **resource_counts(parent),
                        "active_sessions": manager.active_sessions,
                        **({"gc_counts": gc.get_count()} if allocations else {}),
                    },
                )
                if allocations and tick >= next_diagnostic:
                    diagnostic(stream, output, next_diagnostic, elapsed)
                    next_diagnostic += 300
                tick += 10

        sampling = asyncio.create_task(monitor())
        try:
            while time.monotonic() - start < total:
                if sampling.done():
                    await sampling
                if mode == "workload":
                    if allocations:
                        await cycle(manager, url)
                    else:
                        busy = await measured_cycle(
                            manager,
                            url,
                            parent,
                            start,
                            iteration + 1 if composed else None,
                        )
                        write_row(stream, {**busy, "iteration": iteration + 1})
                else:
                    await asyncio.sleep(
                        min(4, max(0, total - (time.monotonic() - start)))
                    )
                iteration += 1
                counts = resource_counts(parent)
                assert counts["processes"] == 0 and manager.active_sessions == 0, counts
                row = {
                    "kind": "cleanup",
                    "elapsed_seconds": time.monotonic() - start,
                    "iteration": iteration,
                    **counts,
                    "active_sessions": manager.active_sessions,
                }
                write_row(stream, row)
                if iteration % 30 == 0:
                    print(json.dumps(row), flush=True)
            await sampling
        except (
            AeroError,
            OSError,
            RuntimeError,
            AssertionError,
            ValueError,
            KeyError,
            psutil.Error,
        ) as exc:
            error = {"type": type(exc).__name__, "detail": str(exc)}
        finally:
            sampling.cancel()
            await asyncio.gather(sampling, return_exceptions=True)
            try:
                await manager.close_all()
            except (
                AeroError,
                OSError,
                RuntimeError,
                subprocess.SubprocessError,
            ) as exc:
                error = {"type": type(exc).__name__, "detail": str(exc)}
            if allocations:
                tracemalloc.stop()
        elapsed = time.monotonic() - start
    source_unchanged = True
    try:
        verify_freeze(ROOT, manifest)
    except RuntimeError:
        source_unchanged = False
    return {
        "mode": mode,
        "duration_seconds": elapsed,
        "warmup_seconds": warmup,
        "requested_measured_seconds": seconds,
        "measured_seconds": elapsed - warmup,
        "iterations": iteration,
        "workload_cycles": iteration if mode == "workload" else 0,
        "error": error,
        "source_unchanged": source_unchanged,
        "commit": manifest["commit"],
        "source_sha256": manifest["source_sha256"],
        "platform": platform.platform(),
        "python": platform.python_version(),
        "completed_at": datetime.now(UTC).isoformat(),
        "allocation_tracing": allocations,
        "composed": composed,
        "diagnostics_scope": (
            "parent allocations; no forced GC or allocator trimming"
            if allocations
            else "parent resources and sampled busy process-tree RSS; no allocation tracing"
        ),
    }


def assess_untraced(summary, rows):
    result = assess(
        rows, summary["warmup_seconds"], summary["requested_measured_seconds"]
    )
    violations = result["violations"]
    if summary["error"]:
        violations.append("runtime_error")
    if not summary["source_unchanged"]:
        violations.append("frozen_source_changed")
    if summary["measured_seconds"] < 1800 or summary["warmup_seconds"] != 300:
        violations.append("duration")
    periodic = [r for r in rows if r["kind"] == "sample"]
    if not covered(periodic, 10):
        violations.append("sample_coverage")
    if summary["allocation_tracing"] or any(r["kind"] == "diagnostic" for r in rows):
        violations.append("allocation_diagnostics")
    cleanup = [
        r
        for r in rows
        if r["kind"] == "cleanup" and r["elapsed_seconds"] >= summary["warmup_seconds"]
    ]
    if cleanup:
        for metric in ("threads", "fds", "processes", "active_sessions"):
            expected = (
                0 if metric in {"processes", "active_sessions"} else cleanup[0][metric]
            )
            if any(r[metric] != expected for r in cleanup):
                violations.append("final_cleanup_" + metric)
    busy = [r for r in rows if r["kind"] == "busy_tree"]
    expected_cycles = summary["iterations"] if summary["mode"] == "workload" else 0
    if [r["iteration"] for r in busy] != list(range(1, expected_cycles + 1)) or any(
        not r["complete_live_samples"]
        or r["denied_reads_total"]
        or r["tree_rss_bytes"] <= r["parent_rss_bytes"]
        or not r["processes"]
        for r in busy
    ):
        violations.append("busy_tree_coverage")
    values = sorted(r["tree_rss_bytes"] for r in busy)
    measured = [r for r in busy if r["elapsed_seconds"] >= summary["warmup_seconds"]]
    early = [
        r["tree_rss_bytes"]
        for r in measured
        if r["elapsed_seconds"] < summary["warmup_seconds"] + 60
    ]
    late = [
        r["tree_rss_bytes"]
        for r in measured
        if r["elapsed_seconds"]
        >= summary["warmup_seconds"] + summary["requested_measured_seconds"] - 60
    ]
    result.update(
        sample_count=len(periodic),
        busy_cycles=len(busy),
        tree_racing_reads=sum(r["incomplete_reads_total"] for r in busy),
        tree_rss_min_bytes=min(values) if values else None,
        tree_rss_median_bytes=statistics.median(values) if values else None,
        tree_rss_max_bytes=max(values) if values else None,
        tree_rss_early_median_bytes=statistics.median(early) if early else None,
        tree_rss_late_median_bytes=statistics.median(late) if late else None,
    )
    return result


def analyze(output):
    summary = json.loads((output / "run.json").read_text())
    rows = [
        json.loads(line) for line in (output / "samples.jsonl").read_text().splitlines()
    ]
    if summary.get("allocation_tracing") is False:
        assessment = assess_untraced(summary, rows)
        if summary.get("composed") and summary["mode"] == "workload":
            from benchmarks.phase2.snapshot_observer import assess_pss

            pss = output / "pss.jsonl"
            peaks = (
                [json.loads(line) for line in pss.read_text().splitlines()]
                if pss.exists()
                else []
            )
            assessment.update(assess_pss(peaks, summary["iterations"]))
            if not assessment["pss_coverage"]:
                assessment["violations"].append("pss_coverage")
            cleanup = [r for r in rows if r["kind"] == "cleanup"]
            if (
                not cleanup
                or cleanup[-1]["elapsed_seconds"]
                < summary["warmup_seconds"] + summary["requested_measured_seconds"]
                or [r["iteration"] for r in cleanup]
                != list(range(1, summary["iterations"] + 1))
            ):
                assessment["violations"].append("cleanup_coverage")
        if list(output.glob("*.snapshot")):
            assessment["violations"].append("allocation_snapshot_files")
        result = {
            **summary,
            **assessment,
            "success": not assessment["violations"],
            "thirty_minute_gate_eligible": not assessment["violations"],
        }
        with (output / "analysis.json").open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2)
        print(json.dumps(result))
        return result["success"]
    assessment = assess(
        rows, summary["warmup_seconds"], summary["requested_measured_seconds"]
    )
    diagnostics = [r for r in rows if r["kind"] == "diagnostic"]
    samples = [r for r in rows if r["kind"] == "sample"]
    violations = assessment["violations"]
    if summary["error"]:
        violations.append("runtime_error")
    if not summary["source_unchanged"]:
        violations.append("frozen_source_changed")
    if summary["measured_seconds"] < 1800 or summary["warmup_seconds"] != 300:
        violations.append("duration")
    if not covered(samples, 10):
        violations.append("sample_coverage")
    if not covered(diagnostics, 300):
        violations.append("diagnostic_coverage")
    comparisons = []
    baseline = next((r for r in diagnostics if r["scheduled_seconds"] == 300), None)
    if baseline:
        before = tracemalloc.Snapshot.load(str(output / baseline["snapshot"]))
        for row in diagnostics:
            if row["scheduled_seconds"] <= 300:
                continue
            after = tracemalloc.Snapshot.load(str(output / row["snapshot"]))
            diffs = after.compare_to(before, "lineno")
            comparisons.append(
                {
                    "scheduled_seconds": row["scheduled_seconds"],
                    "total_size_diff": sum(d.size_diff for d in diffs),
                    "total_count_diff": sum(d.count_diff for d in diffs),
                    "top_growth": [
                        {
                            "location": str(d.traceback),
                            "size_diff": d.size_diff,
                            "count_diff": d.count_diff,
                        }
                        for d in diffs[:20]
                    ],
                }
            )
    result = {
        **summary,
        **assessment,
        "success": not violations,
        "sample_count": len(samples),
        "diagnostics": diagnostics,
        "allocation_diffs": comparisons,
        "thirty_minute_gate_eligible": not violations,
    }
    with (output / "analysis.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k not in {"diagnostics", "allocation_diffs"}
            }
        )
    )
    return result["success"]


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    freezing = commands.add_parser("freeze")
    freezing.add_argument("output", type=Path)
    analysis = commands.add_parser("analyze")
    analysis.add_argument("output", type=Path)
    running = commands.add_parser("run")
    running.add_argument("mode", choices=("control", "workload"))
    running.add_argument("manifest", type=Path)
    running.add_argument("output", type=Path)
    running.add_argument("--warmup", type=int, default=300)
    running.add_argument("--seconds", type=int, default=1800)
    running.add_argument("--shortened", action="store_true")
    running.add_argument("--no-allocations", action="store_true")
    running.add_argument("--composed", action="store_true")
    args = parser.parse_args()
    if args.command == "freeze":
        freeze(args.output)
    elif args.command == "analyze":
        raise SystemExit(0 if analyze(args.output) else 1)
    else:
        if (
            args.seconds <= 0
            or args.warmup < 0
            or ((args.seconds < 1800 or args.warmup != 300) and not args.shortened)
        ):
            parser.error("Full runs require 300 warmup and >=1800 measured seconds")
        manifest = json.loads(args.manifest.read_text())
        output = output_directory(ROOT, args.output)
        result = asyncio.run(
            run(
                args.mode,
                manifest,
                output,
                args.warmup,
                args.seconds,
                allocations=not args.no_allocations,
                composed=args.composed,
            )
        )
        result["freeze_sha256"] = sha256(args.manifest)
        with (output / "run.json").open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2)
        print(json.dumps(result))
        raise SystemExit(1 if result["error"] or not result["source_unchanged"] else 0)


if __name__ == "__main__":
    main()
