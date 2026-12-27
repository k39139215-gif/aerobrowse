"""Independently cross-check raw memory receipts before archiving them."""

import hashlib
import json
import statistics
import subprocess
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

out = Path(__file__).resolve().parent
repo = out.parent / "aero-speed"
freeze = json.loads((out / "freeze.json").read_text())
comparison = json.loads((out / "comparison.json").read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


assert subprocess.check_output(
    ["git", "status", "--porcelain=v1"], cwd=repo
) == b""
assert all(digest(repo / name) == value for name, value in freeze["files"].items())
sources = sorted(
    path
    for directory in ("aerobrowse", "rust_core/src", "benchmarks")
    for path in (repo / directory).rglob("*")
    if path.is_file()
    and path.suffix in {".py", ".rs", ".js", ".json"}
    and "__pycache__" not in path.parts
)
source_hash = hashlib.sha256()
for path in sources:
    source_hash.update(path.relative_to(repo).as_posix().encode() + b"\0")
    source_hash.update(hashlib.sha256(path.read_bytes()).digest())
assert source_hash.hexdigest() == freeze["source_sha256"]
checks = {}
for name in ("control", "workload-1", "workload-2"):
    folder = out / name
    summary = json.loads((folder / "run.json").read_text())
    analysis = json.loads((folder / "analysis.json").read_text())
    rows = [json.loads(line) for line in (folder / "samples.jsonl").read_text().splitlines()]
    start = summary["warmup_seconds"]
    end = start + summary["requested_measured_seconds"]
    assert summary["error"] is None and summary["source_unchanged"]
    assert summary["duration_seconds"] >= end
    assert summary["allocation_tracing"] is False
    assert not list(folder.glob("*.snapshot"))
    assert not any(r["kind"] == "diagnostic" or "gc_counts" in r for r in rows)
    # Busy rows are emitted at cycle end but timestamp the earlier observed peak.
    for kind in ("sample", "cleanup", "busy_tree"):
        times = [r["elapsed_seconds"] for r in rows if r["kind"] == kind]
        assert times == sorted(times)
    periodic = [r for r in rows if r["kind"] == "sample"]
    assert [r["scheduled_seconds"] for r in periodic] == list(range(0, end + 1, 10))
    assert all(0 <= r["lateness_seconds"] <= 30 for r in periodic)
    cleanup = [r for r in rows if r["kind"] == "cleanup"]
    assert [r["iteration"] for r in cleanup] == list(range(1, summary["iterations"] + 1))
    measured = [r for r in cleanup if r["elapsed_seconds"] >= start]
    assert all(r["processes"] == r["active_sessions"] == 0 for r in cleanup)
    assert all(len({r[key] for r in measured}) == 1 for key in ("threads", "fds"))
    busy = [r for r in rows if r["kind"] == "busy_tree"]
    if name == "control":
        assert not busy and summary["workload_cycles"] == 0
        assert analysis["thirty_minute_gate_eligible"] is False
        assert set(analysis["violations"]) == {
            "shortened", "missing_minutes", "duration", "sample_coverage"
        }
    else:
        assert start == 300 and end == 2100
        assert [r["iteration"] for r in busy] == list(range(1, len(cleanup) + 1))
        assert all(
            r["complete_live_samples"] >= 1
            and r["denied_reads_total"] == 0
            and r["incomplete_reads"] == 0
            and r["tree_rss_bytes"] > r["parent_rss_bytes"]
            and r["processes"] > 0 and r["active_sessions"] == 1
            for r in busy
        )
        bins = [
            [r["parent_rss_bytes"] for r in measured
             if start + minute * 60 <= r["elapsed_seconds"] < start + (minute + 1) * 60]
            for minute in range(30)
        ]
        assert all(bins)
        baseline = statistics.median(bins[0])
        minima = [min(values) for values in bins]
        late = minima[-15:]
        slopes = [(late[j] - late[i]) / (j - i) for i in range(15) for j in range(i + 1, 15)]
        slope = statistics.median(slopes)
        concordance = sum((value > 0) - (value < 0) for value in slopes) / len(slopes)
        assert baseline == analysis["warmed_rss_bytes"]
        assert minima == analysis["minute_minima_bytes"]
        assert slope == analysis["slope_bytes_per_minute"]
        assert concordance == analysis["concordance"]
        assert max(minima) - baseline <= baseline * 0.02
        assert not (concordance >= 0.6 and slope * 30 > baseline * 0.01)
        assert analysis["violations"] == [] and analysis["thirty_minute_gate_eligible"]
    checks[name] = {
        "all_raw_rows_checked": len(rows),
        "cleanup_samples_including_final": len(cleanup),
        "post_warmup_cleanup_samples_including_final": len(measured),
        "first_cleanup_rss_bytes": cleanup[0]["parent_rss_bytes"],
        "final_cleanup_rss_bytes": cleanup[-1]["parent_rss_bytes"],
        "periodic_samples": len(periodic),
        "busy_tree_cycles": len(busy),
        "all_counts_and_registered_decisions_match": True,
    }
suite = ET.parse(out / "python.xml").getroot().find("testsuite")
assert suite is not None and suite.get("failures") == suite.get("errors") == "0"
skips = [
    {"test": case.get("classname") + "::" + case.get("name"),
     "reason": case.find("skipped").get("message")}
    for case in suite.findall("testcase") if case.find("skipped") is not None
]
result = {
    "checked_at_utc": datetime.now(UTC).isoformat(),
    "frozen_commit": freeze["commit"],
    "source_sha256": source_hash.hexdigest(),
    "frozen_files_verified": len(freeze["files"]),
    "git_status_after_runs": "clean",
    "runs": checks,
    "python_suite": {**suite.attrib, "skip_reasons": skips},
    "gate_closed": comparison["gate_closed"],
}
with (out / "post-run-verification.json").open("x", encoding="utf-8") as stream:
    json.dump(result, stream, indent=2)
print(json.dumps(result, indent=2))
