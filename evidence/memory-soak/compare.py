"""Recompute the frozen pair's compact receipt without changing either run."""

import hashlib
import json
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


root = Path(__file__).resolve().parent
freeze = json.loads((root / "freeze.json").read_text())
verification = json.loads((root / "post-run-freeze-verification.json").read_text())
assert verification["passed"] and verification["commit"] == freeze["commit"]
assert verification["freeze_sha256"] == digest(root / "freeze.json")
runs = {}
for mode in ("control", "workload"):
    folder = root / mode
    analysis = json.loads((folder / "analysis.json").read_text())
    rows = [json.loads(line) for line in (folder / "samples.jsonl").read_text().splitlines()]
    assert analysis["commit"] == freeze["commit"]
    assert analysis["source_sha256"] == freeze["source_sha256"]
    assert analysis["freeze_sha256"] == digest(root / "freeze.json")
    assert analysis["success"] and not analysis["violations"]
    assert analysis["source_unchanged"] and analysis["measured_seconds"] >= 1800
    cleanup = [r for r in rows if r["kind"] == "cleanup" and r["elapsed_seconds"] >= 300]
    counts = {key: sorted({r[key] for r in cleanup}) for key in ("threads", "processes", "fds", "active_sessions")}
    assert counts == analysis["cleanup_counts"]
    assert counts["processes"] == [0] and counts["active_sessions"] == [0]
    assert len(counts["threads"]) == len(counts["fds"]) == 1
    sample_rows = [r for r in rows if r["kind"] == "sample"]
    diagnostics = [r for r in rows if r["kind"] == "diagnostic"]
    assert [r["scheduled_seconds"] for r in sample_rows] == list(range(0, 2101, 10))
    assert [r["scheduled_seconds"] for r in diagnostics] == list(range(0, 2101, 300))
    snapshots = {r["snapshot"]: digest(folder / r["snapshot"]) for r in diagnostics}
    maximum_lateness = max(r["lateness_seconds"] for r in sample_rows + diagnostics)
    assert maximum_lateness <= 30
    baseline_diagnostic = diagnostics[1]
    final_diagnostic = diagnostics[-1]
    runs[mode] = {
        "duration_seconds": analysis["duration_seconds"],
        "measured_seconds": analysis["measured_seconds"],
        "workload_cycles": analysis["workload_cycles"],
        "warmed_rss_bytes": analysis["warmed_rss_bytes"],
        "max_minute_minimum_growth_bytes": max(analysis["minute_minima_bytes"]) - analysis["warmed_rss_bytes"],
        "max_minute_minimum_growth_percent": analysis["max_growth_percent"],
        "final_cleanup_rss_bytes": cleanup[-1]["parent_rss_bytes"],
        "slope_bytes_per_minute": analysis["slope_bytes_per_minute"],
        "concordance": analysis["concordance"],
        "projected_30_minute_growth_percent": analysis["projected_30_minute_growth_percent"],
        "cleanup_counts_including_last_cycle": counts,
        "measured_bin_cleanup_samples": analysis["cleanup_samples"],
        "post_warmup_cleanup_samples_including_last_cycle": len(cleanup),
        "periodic_samples": len(sample_rows),
        "snapshot_sha256": snapshots,
        "maximum_lateness_seconds": maximum_lateness,
        "final_live_traced_growth_bytes": analysis["allocation_diffs"][-1]["total_size_diff"],
        "final_live_traced_growth_allocations": analysis["allocation_diffs"][-1]["total_count_diff"],
        "tracer_overhead_growth_bytes": final_diagnostic["tracer_overhead_bytes"] - baseline_diagnostic["tracer_overhead_bytes"],
        "gc_collections_after_warmup": sum(g["collections"] for g in final_diagnostic["gc_stats"]) - sum(g["collections"] for g in baseline_diagnostic["gc_stats"]),
        "gc_uncollectable": max(g["uncollectable"] for r in diagnostics for g in r["gc_stats"]),
        "historical_monotonic_windows": analysis["historical_monotonic_windows"],
        "registered_protocol_pass": True,
    }
result = {
    "commit": freeze["commit"],
    "source_sha256": freeze["source_sha256"],
    "freeze_sha256": digest(root / "freeze.json"),
    "scope": "30-minute Python parent memory and browser-worker cleanup on this Linux/WSL fixture",
    "thirty_minute_gate_closed": True,
    "runs": runs,
    "historical_failed_receipts": verification["historical_failed_receipts"],
    "limitations": [
        "The previous detector still flags workload windows; its failed receipt remains failed.",
        "RSS growth is measured; its exact allocator or native cause is not proven.",
        "Tracing covers parent Python allocations only; RSS includes memory outside that trace.",
        "Sequential create/navigate/fill/click/close on one owned fixture; no indefinite or native Rust soak claim.",
        "No hosted CI, macOS, or Windows browser-isolation acceptance run.",
    ],
}
with (root / "comparison.json").open("x") as stream:
    json.dump(result, stream, indent=2)
print(json.dumps({"gate_closed": result["thirty_minute_gate_closed"], "modes": list(runs)}))
