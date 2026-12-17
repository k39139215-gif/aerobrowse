"""Replay raw current-source memory evidence independently of the analyzer."""

import argparse
import hashlib
import json
import math
import statistics
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import psutil


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def distribution(items):
    values = sorted(items)
    return {
        "median_bytes": statistics.median(values),
        "p95_bytes": values[math.ceil(len(values) * 0.95) - 1],
        "min_bytes": min(values),
        "max_bytes": max(values),
        "count": len(values),
    }


def verify(root, output):
    frozen = json.loads((output / "freeze.json").read_text())
    for name, expected in frozen["files"].items():
        assert sha(root / name) == expected, name
    freeze_hash = sha(output / "freeze.json")
    report = {
        "verified_at": datetime.now(UTC).isoformat(),
        "commit": frozen["commit"],
        "source_sha256": frozen["source_sha256"],
        "frozen_files_verified": len(frozen["files"]),
        "freeze_sha256": freeze_hash,
    }
    identities = set()
    for mode, end in (("control", 300), ("workload", 2100)):
        folder = output / mode
        analysis = json.loads((folder / "analysis.json").read_text())
        data = rows(folder / "samples.jsonl")
        assert analysis["error"] is None and analysis["source_unchanged"]
        assert analysis["commit"] == frozen["commit"]
        assert analysis["source_sha256"] == frozen["source_sha256"]
        assert analysis["freeze_sha256"] == freeze_hash
        assert analysis["composed"] and not analysis["allocation_tracing"]
        assert analysis["mode"] == mode and analysis["duration_seconds"] >= end
        assert not list(folder.glob("*.snapshot"))
        assert all(r["kind"] != "diagnostic" and "gc_counts" not in r for r in data)
        samples = [r for r in data if r["kind"] == "sample"]
        cleanups = [r for r in data if r["kind"] == "cleanup"]
        busy = [r for r in data if r["kind"] == "busy_tree"]
        assert [r["scheduled_seconds"] for r in samples] == list(range(0, end + 1, 10))
        assert all(0 <= r["lateness_seconds"] <= 30 for r in samples)
        assert cleanups[-1]["elapsed_seconds"] >= end
        assert [r["iteration"] for r in cleanups] == list(
            range(1, analysis["iterations"] + 1)
        )
        assert all(r["processes"] == r["active_sessions"] == 0 for r in cleanups)
        measured = [
            r for r in cleanups if r["elapsed_seconds"] >= analysis["warmup_seconds"]
        ]
        assert all(len({r[k] for r in measured}) == 1 for k in ("threads", "fds"))
        counts = {
            k: sorted({r[k] for r in measured})
            for k in ("threads", "fds", "processes", "active_sessions")
        }
        report[mode] = {
            "cycles": analysis["workload_cycles"],
            "measured_seconds": analysis["measured_seconds"],
            "scheduled_samples": len(samples),
            "max_lateness_seconds": max(r["lateness_seconds"] for r in samples),
            "cleanup_rows": len(cleanups),
            "post_warmup_cleanups_including_final": len(measured),
            "cleanup_counts": counts,
            "final_cleanup": cleanups[-1],
        }
        if mode == "control":
            assert not busy and not analysis["workload_cycles"]
            assert not analysis["thirty_minute_gate_eligible"]
            assert set(analysis["violations"]) == {
                "shortened",
                "missing_minutes",
                "duration",
                "sample_coverage",
            }
            continue
        assert (
            analysis["warmup_seconds"] == 300 and analysis["measured_seconds"] >= 1800
        )
        bins = [
            [
                r["parent_rss_bytes"]
                for r in measured
                if t <= r["elapsed_seconds"] < t + 60
            ]
            for t in range(300, 2100, 60)
        ]
        assert all(bins)
        baseline = statistics.median(bins[0])
        minima = list(map(min, bins))
        late = minima[-15:]
        slopes = [
            (late[j] - late[i]) / (j - i) for i in range(15) for j in range(i + 1, 15)
        ]
        slope = statistics.median(slopes)
        concordance = sum((s > 0) - (s < 0) for s in slopes) / len(slopes)
        assert baseline == analysis["warmed_rss_bytes"]
        assert minima == analysis["minute_minima_bytes"]
        assert (
            slope == analysis["slope_bytes_per_minute"]
            and concordance == analysis["concordance"]
        )
        passed = max(minima) - baseline <= baseline * 0.02 and not (
            concordance >= 0.6 and slope * 30 > baseline * 0.01
        )
        assert passed == analysis["thirty_minute_gate_eligible"] == analysis["success"]
        assert not analysis["violations"] and passed
        peaks = rows(folder / "pss.jsonl")
        assert len(peaks) == len(busy) == len(cleanups) == analysis["workload_cycles"]
        errors = Counter()
        for i, (p, b) in enumerate(zip(peaks, busy), 1):
            assert p["iteration"] == b["iteration"] == i
            peak = p["peak"]
            assert peak["complete"] and not peak["errors"]
            assert peak["members"][0]["pid"] == p["pid"]
            assert (
                len({m["pid"] for m in peak["members"]})
                == len(peak["members"])
                == peak["processes"]
                > 1
            )
            assert p["live_samples"] > 0 and b["complete_live_samples"] > 0
            assert not b["denied_reads_total"] and not b["incomplete_reads"]
            assert all(
                sum(m[k] for m in peak["members"]) == peak[k] > 0
                for k in ("rss_bytes", "pss_bytes")
            )
            identities.update((m["pid"], m["created_at"]) for m in peak["members"])
            errors.update(p["errors"])
        assert not (
            errors.keys()
            - {
                "NoSuchProcess",
                "FileNotFoundError",
                "ProcessLookupError",
                "ZombieProcess",
            }
        )
        report[mode].update(
            warmed_rss_bytes=baseline,
            max_minimum_growth_bytes=max(minima) - baseline,
            max_minimum_growth_percent=(max(minima) - baseline) / baseline * 100,
            slope_bytes_per_minute=slope,
            concordance=concordance,
            rss=distribution(
                r["tree_rss_bytes"] for r in busy if 300 <= r["elapsed_seconds"] < 2100
            ),
            pss=distribution(
                r["peak"]["pss_bytes"]
                for r in peaks
                if 300 <= r["peak"]["elapsed_seconds"] < 2100
            ),
            pss_samples=sum(r["samples"] for r in peaks),
            pss_incomplete=sum(r["incomplete"] for r in peaks),
            pss_errors=dict(errors),
            pss_process_counts=dict(Counter(r["peak"]["processes"] for r in peaks)),
        )
    survivors = []
    for pid, birth in identities:
        try:
            if psutil.Process(pid).create_time() == birth:
                survivors.append(pid)
        except psutil.NoSuchProcess:
            pass
    cgroups = sorted(
        p.name for p in Path("/sys/fs/cgroup").glob("aerobrowse-portable-check-*")
    )
    assert not survivors and not cgroups
    report.update(
        success=True,
        observed_process_identities=len(identities),
        survivors=survivors,
        runner_cgroups=cgroups,
    )
    report["receipt_sha256"] = {
        p.relative_to(output).as_posix(): sha(p)
        for p in sorted(output.rglob("*"))
        if p.is_file()
        and p.suffix in {".json", ".jsonl", ".txt"}
        and p.name != "verification.json"
    }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = verify(args.root.resolve(), args.output.resolve())
    with (args.output / "verification.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(result, indent=2))
