"""Offline comparison of immutable replication receipts, including failed runs."""

import hashlib
import json
import statistics
import subprocess
from pathlib import Path

out = Path(__file__).resolve().parent
repo = out.parent / "aero-speed"
freeze = json.loads((out / "freeze.json").read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


changed = [name for name, value in freeze["files"].items() if digest(repo / name) != value]
assert not changed, changed
status = subprocess.check_output(["git", "status", "--porcelain=v1"], cwd=repo, text=True)
head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
assert not status and head == freeze["commit"], (status, head)
old_root = repo / "evidence/memory-soak"
old = json.loads((old_root / "workload/analysis.json").read_text())
old_freeze = json.loads((old_root / "freeze.json").read_text())
product_files = [name for name in old_freeze["files"] if name.startswith(("aerobrowse/", "rust_core/"))]
assert all(digest(repo / name) == old_freeze["files"][name] for name in product_files)
old_index = json.loads((old_root / "RECEIPTS.json").read_text())
assert all(digest(old_root / name) == value["sha256"] for name, value in old_index["files"].items())
assert all(digest(repo / name) == value for name, value in old_index["historical_failed_receipts"].items())
runs = {}
for name in ("control", "workload-1", "workload-2"):
    folder = out / name
    summary = json.loads((folder / "run.json").read_text())
    analysis = json.loads((folder / "analysis.json").read_text())
    rows = [json.loads(line) for line in (folder / "samples.jsonl").read_text().splitlines()]
    cleanup = [r for r in rows if r["kind"] == "cleanup"]
    periodic = [r for r in rows if r["kind"] == "sample"]
    busy = [r for r in rows if r["kind"] == "busy_tree"]
    total = summary["warmup_seconds"] + summary["requested_measured_seconds"]
    control_valid = (
        name == "control" and summary["duration_seconds"] >= 300
        and summary["error"] is None and summary["source_unchanged"]
        and [r["scheduled_seconds"] for r in periodic] == list(range(0, 301, 10))
        and all(r["processes"] == r["active_sessions"] == 0 for r in cleanup)
        and all(len({r[m] for r in cleanup}) == 1 for m in ("threads", "fds"))
        and max(r["lateness_seconds"] for r in periodic) <= 30
    )
    assert summary["commit"] == head and summary["source_sha256"] == freeze["source_sha256"]
    assert summary["freeze_sha256"] == digest(out / "freeze.json")
    assert summary["allocation_tracing"] is False and not list(folder.glob("*.snapshot"))
    assert not any("gc_counts" in r or r["kind"] == "diagnostic" for r in rows)
    assert [r["iteration"] for r in cleanup] == list(range(1, summary["iterations"] + 1))
    measured_busy = [r for r in busy if summary["warmup_seconds"] <= r["elapsed_seconds"] < total]
    values = sorted(r["tree_rss_bytes"] for r in measured_busy)
    runs[name] = {
        **analysis,
        "control_diagnostic_valid": control_valid if name == "control" else None,
        "final_cleanup": cleanup[-1],
        "max_periodic_parent_rss_bytes": max(r["parent_rss_bytes"] for r in periodic),
        "max_lateness_seconds": max(r["lateness_seconds"] for r in periodic),
        "total_tree_samples": sum(r["tree_samples"] for r in busy),
        "tree_sample_phases_at_max": sorted({r["phase"] for r in busy}),
        "measured_busy_samples": len(values),
        "measured_tree_rss_median_bytes": statistics.median(values) if values else None,
        "measured_tree_rss_p95_bytes": values[(len(values) * 95 + 99) // 100 - 1] if values else None,
        "measured_tree_rss_max_bytes": max(values) if values else None,
        "versus_tracing_on": {
            "baseline_rss_difference_bytes": analysis.get("warmed_rss_bytes", 0) - old["warmed_rss_bytes"],
            "growth_difference_percentage_points": analysis.get("max_growth_percent", 0) - old["max_growth_percent"],
            "slope_difference_bytes_per_minute": analysis.get("slope_bytes_per_minute", 0) - old["slope_bytes_per_minute"],
        } if name != "control" else None,
    }
result = {
    "frozen_commit": head,
    "source_sha256": freeze["source_sha256"],
    "freeze_sha256": digest(out / "freeze.json"),
    "tracked_files_verified": len(freeze["files"]),
    "git_status_after_runs": status,
    "product_files_unchanged_from_tracing_on": len(product_files),
    "previous_receipts_unchanged": True,
    "gate_closed": runs["control"]["control_diagnostic_valid"] and all(runs[n]["thirty_minute_gate_eligible"] for n in ("workload-1", "workload-2")),
    "runs": runs,
    "tracing_on_reference": {key: old[key] for key in ("commit", "duration_seconds", "workload_cycles", "warmed_rss_bytes", "max_growth_percent", "last_growth_bytes", "slope_bytes_per_minute", "concordance", "projected_30_minute_growth_percent", "cleanup_counts")},
    "limits": ["Summed process RSS double-counts shared pages", "100 ms tree samples are not exact instantaneous peaks", "Control is shortened and cannot close a 30-minute gate", "Different monitor configurations; no performance or memory-improvement claim"],
}
with (out / "comparison.json").open("x") as stream:
    json.dump(result, stream, indent=2)
print(json.dumps({"gate_closed": result["gate_closed"], "commit": head, "files_verified": len(freeze["files"])}))
