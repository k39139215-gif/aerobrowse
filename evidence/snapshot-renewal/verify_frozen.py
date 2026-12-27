"""Run in the external results folder with Windows Python before archiving."""
import hashlib
import json
import math
import statistics
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

out = Path(__file__).resolve().parent
repo = out.parent / "aero-speed"
sys.path.insert(0, str(repo))
from benchmarks.provenance import source_metadata


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def distribution(rows, field):
    values = sorted(row[field] for row in rows if 300 <= row["elapsed_seconds"] < 2100)
    return {
        "measured_peaks": len(values),
        "median_bytes": statistics.median(values),
        "p95_bytes": values[math.ceil(len(values) * 0.95) - 1],
        "min_bytes": min(values),
        "max_bytes": max(values),
        "early_median_bytes": statistics.median(row[field] for row in rows if 300 <= row["elapsed_seconds"] < 360),
        "late_median_bytes_including_final": statistics.median(row[field] for row in rows if 2040 <= row["elapsed_seconds"]),
    }


frozen = json.loads((out / "freeze.json").read_bytes())
assert subprocess.check_output(["git", "status", "--porcelain"], cwd=repo) == b""
source = source_metadata(repo)
assert frozen["commit"] == source["revision"]
assert frozen["source_sha256"] == source["source_sha256"]
assert frozen["git_status"] == "clean"
assert set(frozen["files"]) == set(subprocess.check_output(["git", "ls-files", "-z"], cwd=repo).decode().strip("\0").split("\0"))
for name, digest in frozen["files"].items():
    assert sha(repo / name) == digest, name
manifest_hash = sha(out / "freeze.json")
report = {"verified_at": datetime.now(timezone.utc).isoformat(), "source": source,
          "freeze_sha256": manifest_hash, "tracked_files": len(frozen["files"]), "git_status": "clean"}
for name, end in [("control", 300), ("workload", 2100)]:
    folder = out / name
    data = json.loads((folder / "analysis.json").read_bytes())
    assert data["commit"] == frozen["commit"] and data["source_sha256"] == source["source_sha256"]
    assert data["freeze_sha256"] == manifest_hash and data["source_unchanged"]
    assert data["error"] is None and data["composed"] and not data["allocation_tracing"]
    assert not list(folder.glob("*.snapshot"))
    assert data["duration_seconds"] >= end and data["mode"] == name
    rows = lines(folder / "samples.jsonl")
    assert not any(r["kind"] == "diagnostic" or "gc_counts" in r for r in rows)
    periodic = [r for r in rows if r["kind"] == "sample"]
    assert [r["scheduled_seconds"] for r in periodic] == list(range(0, end+1, 10))
    assert all(0 <= r["lateness_seconds"] <= 30 for r in periodic)
    cleanup = [r for r in rows if r["kind"] == "cleanup"]
    assert cleanup[-1]["elapsed_seconds"] >= end
    assert [r["iteration"] for r in cleanup] == list(range(1, data["iterations"]+1))
    measured = [r for r in cleanup if r["elapsed_seconds"] >= data["warmup_seconds"]]
    assert all(r["processes"] == r["active_sessions"] == 0 for r in cleanup)
    assert all(len({r[k] for r in measured}) == 1 for k in ("threads", "fds"))
    busy = [r for r in rows if r["kind"] == "busy_tree"]
    stats = {"cleanup_rows": len(cleanup), "post_warmup_including_final": len(measured),
             "final_cleanup": cleanup[-1], "scheduled_samples": len(periodic),
             "max_lateness_seconds": max(r["lateness_seconds"] for r in periodic)}
    report[name] = stats
    if name == "control":
        assert not busy and not data["workload_cycles"] and not data["thirty_minute_gate_eligible"]
        assert set(data["violations"]) == {"shortened", "missing_minutes", "duration", "sample_coverage"}
        continue
    assert data["warmup_seconds"] == 300 and data["measured_seconds"] >= 1800
    bins = [[r["parent_rss_bytes"] for r in measured if t <= r["elapsed_seconds"] < t + 60] for t in range(300, 2100, 60)]
    baseline = statistics.median(bins[0])
    minima = list(map(min, bins))
    late = minima[-15:]
    slopes = [(late[j] - late[i])/(j - i) for i in range(15) for j in range(i+1,15)]
    slope = statistics.median(slopes)
    concordance = sum((s>0) - (s<0) for s in slopes) / len(slopes)
    assert minima == data["minute_minima_bytes"] and baseline == data["warmed_rss_bytes"]
    assert slope == data["slope_bytes_per_minute"] and concordance == data["concordance"]
    assert (max(minima)-baseline)/baseline * 100 == data["max_growth_percent"]
    passed = max(minima)-baseline <= baseline*0.02 and not (concordance >= 0.6 and slope*30 > baseline*0.01)
    peaks = lines(folder / "pss.jsonl")
    assert len(peaks) == len(busy) == len(cleanup) == data["workload_cycles"]
    assert len({r["pid"] for r in peaks}) == 1
    errors = Counter()
    for i, (r, b, c) in enumerate(zip(peaks, busy, cleanup), 1):
        assert i == r["iteration"] == b["iteration"] == c["iteration"]
        assert b["complete_live_samples"] and b["processes"] and b["active_sessions"] == 1
        assert not b["denied_reads_total"] and not b["incomplete_reads"]
        assert b["tree_rss_bytes"] > b["parent_rss_bytes"]
        assert 0 < r["live_samples"] <= r["samples"] - r["incomplete"]
        errors.update(r["errors"])
        p = r["peak"]
        assert p["complete"] and not p["errors"] and p["members"][0]["pid"] == r["pid"]
        assert len({v["pid"] for v in p["members"]}) == len(p["members"]) == p["processes"] > 1
        assert all(v["created_at"] > 0 for v in p["members"])
        for key in ("pss_bytes", "rss_bytes"):
            assert sum(v[key] for v in p["members"]) == p[key] > 0
        lower = 0 if i == 1 else cleanup[i-2]["elapsed_seconds"]
        assert lower <= b["elapsed_seconds"] <= c["elapsed_seconds"]
        assert lower <= p["elapsed_seconds"] <= c["elapsed_seconds"]
    assert not (errors.keys() - {"NoSuchProcess", "FileNotFoundError", "ProcessLookupError", "ZombieProcess"})
    stats.update(rss=distribution(busy, "tree_rss_bytes"), pss=distribution([r["peak"] for r in peaks], "pss_bytes"),
                 pss_samples=sum(r["samples"] for r in peaks), pss_incomplete=sum(r["incomplete"] for r in peaks),
                 pss_errors=dict(errors), rss_samples=sum(r["tree_samples"] for r in busy),
                 pss_process_counts=dict(Counter(r["peak"]["processes"] for r in peaks)),
                 pss_phases=dict(Counter(r["peak"]["phase"] for r in peaks)))
    assert data["pss_coverage"] and passed == data["thirty_minute_gate_eligible"]
    report["gate_passed"] = passed
with (out / "post-run-verification.json").open("x") as stream:
    json.dump(report, stream, indent=2)
print(json.dumps(report, indent=2))
