"""Offline report of every measured fixture, preserving losses and denominators."""

import json
from pathlib import Path

repo = Path(__file__).resolve().parent.parent / "aero-speed"
root = repo / "evidence/compatibility"
truth = json.loads((repo / "tests/compatibility/ground_truth.json").read_text())["cases"]
indexed = {case["id"]: case for case in truth}
reports = {}
for phase in ("before", "after"):
    rows = [json.loads(line) for line in (root / phase / "results.jsonl").read_text().splitlines()]
    assert [row["id"] for row in rows] == list(indexed)
    engines = {}
    for mode in ("turbo", "fidelity"):
        results = [row["engines"][mode] for row in rows]
        scores = [result["metrics"] for result in results]
        engines[mode] = {
            "successful_requests": sum(result["snapshot"].get("success", False) for result in results),
            "ready_fixtures": sum(result["readiness_error"] is None for result in results),
            "found_strings": sum(score["found_strings"] for score in scores),
            "expected_strings": sum(score["expected_strings"] for score in scores),
            "excluded_strings": sum(score["prohibited_strings"] - len(score["leaked_strings"]) for score in scores),
            "prohibited_strings": sum(score["prohibited_strings"] for score in scores),
            "correct_actions": sum(score["correct_actions"] for score in scores),
            "expected_actions": sum(score["expected_actions"] for score in scores),
            "actual_actions": sum(score["actual_actions"] for score in scores),
            "correct_table_cells": sum(cell["matched"] for score in scores for cell in score["table_cells"]),
            "expected_table_cells": sum(len(score["table_cells"]) for score in scores),
            "correct_action_states": sum(item["matched"] for score in scores for item in score["action_states"]),
            "expected_action_states": sum(len(score["action_states"]) for score in scores),
            "cleanup_descendants": sorted({result["cleanup_descendants"] for result in results}),
        }
        if mode == "turbo":
            engines[mode]["correct_escalations"] = sum(result["escalation_correct"] for result in results)
    memory = [row["memory"] for row in rows]
    peaks = [m["busiest_complete_sample"] for m in memory]
    assert all(peak and peak["complete"] for peak in peaks)
    assert all(peak["pss_bytes"] == sum(member["pss_bytes"] for member in peak["members"]) for peak in peaks)
    reports[phase] = {
        "fixtures": len(rows), "engines": engines,
        "memory": {"covered_fixtures": sum(m["coverage_valid"] for m in memory),
                   "observations": sum(m["samples"] for m in memory),
                   "incomplete_observations": sum(m["incomplete_samples"] for m in memory),
                   "min_busiest_pss_bytes": min(p["pss_bytes"] for p in peaks),
                   "max_busiest_pss_bytes": max(p["pss_bytes"] for p in peaks)},
    }

after = [json.loads(line) for line in (root / "after/results.jsonl").read_text().splitlines()]
lines = ["# Per-fixture compatibility measurements", "",
         "All fractions retain their denominators. Static CSR misses remain measured losses.",
         "The exclusion column is prohibited-string exclusion, not conventional precision.",
         "PSS/RSS are MiB at the same busiest complete PSS sample; exact bytes and PID", 
         "identities are in `after/results.jsonl`. Shared-page accounting and sequential", 
         "sampling limits apply. Empty expectations are shown as n/a.", "",
         "| Fixture | Static recall | Browser recall | Static/browser exclusion | Static/browser correct actions | Static/browser table cells | Escalation | PSS MiB | RSS MiB |",
         "| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |"]
for row in after:
    static = row["engines"]["turbo"]["metrics"]
    browser = row["engines"]["fidelity"]["metrics"]
    peak = row["memory"]["busiest_complete_sample"]

    def fraction(score, key, total):
        return f"{score[key]}/{score[total]}" if score[total] else "n/a"

    def excluded(score):
        return f"{score['prohibited_strings']-len(score['leaked_strings'])}/{score['prohibited_strings']}"

    def cells(score):
        values = score["table_cells"]
        return f"{sum(c['matched'] for c in values)}/{len(values)}" if values else "n/a"

    lines.append(f"| {row['id']} | {fraction(static,'found_strings','expected_strings')} | {fraction(browser,'found_strings','expected_strings')} | {excluded(static)} / {excluded(browser)} | {fraction(static,'correct_actions','expected_actions')} / {fraction(browser,'correct_actions','expected_actions')} | {cells(static)} / {cells(browser)} | {'correct' if row['engines']['turbo']['escalation_correct'] else 'MISS'} | {peak['pss_bytes']/1048576:.3f} | {peak['rss_bytes']/1048576:.3f} |")
lines += ["", "## Engine differences", ""]
for row in after:
    static, browser = (row["engines"][mode]["metrics"] for mode in ("turbo", "fidelity"))
    if static["missing_strings"] or static["missing_actions"] or static["extra_actions"]:
        lines.append(f"- {row['id']}: static missing strings {json.dumps(static['missing_strings'])}; missing actions {json.dumps(static['missing_actions'])}; extra actions {json.dumps(static['extra_actions'])}. Browser missing strings/actions: {len(browser['missing_strings'])}/{len(browser['missing_actions'])}.")
with (root / "summary.json").open("x", encoding="utf-8", newline="\n") as stream:
    json.dump(reports, stream, indent=2)
with (root / "MATRIX.md").open("x", encoding="utf-8", newline="\n") as stream:
    stream.write("\n".join(lines) + "\n")
print(json.dumps(reports, indent=2))
