"""Validate and summarize only the registered cold observations."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import median

from benchmarks.compatibility.fixtures import HELD_OUT, cases
from benchmarks.head_to_head.report import distribution, quality, replay
from benchmarks.head_to_head.scoring import compare

NAMES = {
    "S": "AeroBrowse Turbo",
    "B": "AeroBrowse Fidelity",
    "D": "Obscura default",
    "J": "Obscura networkidle0",
}


def analyze(data, output):
    fixtures = cases() + json.loads(HELD_OUT.read_bytes())
    rows = replay(data, fixtures)
    assert len(rows) == 252
    assert all(
        len(r["requests"]) == 1
        and r["warm_ms"] is None
        and r["exit"] == 0
        and not r.get("transport_failure")
        and r["memory"]["valid"]
        for r in rows.values()
    )
    summary = {
        "cells": len(rows),
        "requests": sum(len(r["requests"]) for r in rows.values()),
        "successful_requests": sum(
            bool(r["requests"][0]["metrics"]) for r in rows.values()
        ),
        "warm_requests": 0,
        "unresolved_cleanup": 0,
        "mode": {},
        "comparisons": {},
        "fixture_comparisons": {},
    }
    lines = [
        "# Linux cold-only observations from December 16, 2026",
        "",
        "All 21 pages ran in three sequential rounds across four configurations. Each cell used one fresh process and returned one cold result. No warm request was sent. The raw stream replays through the original scorer and cleanup checks. See [the registered amendment](PROTOCOL.md) and [the original criteria](../CRITERIA.md).",
        "",
        "## Cold latency across all 63 cells per configuration",
        "",
        "These aggregate medians and full ranges describe this run. Classification uses the three rounds for each fixture in the tables below.",
        "",
        "| Configuration | Median ms | Minimum ms | Maximum ms |",
        "| --- | --- | --- | --- |",
    ]
    for engine, name in NAMES.items():
        values = [r["cold_ms"] for r in rows.values() if r["engine"] == engine]
        assert len(values) == 63 and None not in values
        summary["mode"][engine] = {
            "name": name,
            "median_ms": median(values),
            "minimum_ms": min(values),
            "maximum_ms": max(values),
        }
        lines.append(
            f"| {name} | {median(values):.3f} | {min(values):.3f} | {max(values):.3f} |"
        )
    lines.extend(
        [
            "",
            "## Three rounds per fixture",
            "",
            "Median in bold followed by rounds 1 / 2 / 3 in milliseconds. S is Turbo, B is Fidelity, D is Obscura default and J is networkidle0.",
            "",
            "| Fixture | S | B | D | J |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for case in fixtures:
        cells = [
            distribution([rows[r, case["id"], e]["cold_ms"] for r in (1, 2, 3)])
            for e in NAMES
        ]
        lines.append("| " + " | ".join([case["id"], *cells]) + " |")
    lines.extend(
        [
            "",
            "## Pairwise classification under the original spread rule",
            "",
            "Overlapping three-round ranges or a median gap no larger than the larger range are classified as noise. These categories carry no statistical significance guarantee.",
            "",
            "| Pair | Wins | Losses | Within spread | Ties | Unavailable | Aggregate median gap ms |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for a in "SB":
        for b in "DJ":
            pair = f"{a}-{b}"
            details = {}
            for case in fixtures:
                left, right = (
                    [rows[r, case["id"], e]["cold_ms"] for r in (1, 2, 3)]
                    for e in (a, b)
                )
                details[case["id"]] = compare(left, right)
            counts = Counter(details.values())
            gap = summary["mode"][a]["median_ms"] - summary["mode"][b]["median_ms"]
            ratio = summary["mode"][a]["median_ms"] / summary["mode"][b]["median_ms"]
            summary["comparisons"][pair] = {
                "counts": dict(counts),
                "aggregate_median_gap_ms": gap,
                "aggregate_median_ratio": ratio,
            }
            summary["fixture_comparisons"][pair] = details
            lines.append(
                f"| {NAMES[a]} vs {NAMES[b]} | "
                + " | ".join(
                    str(counts[k]) for k in ("win", "loss", "noise", "tie", "n/a")
                )
                + f" | {gap:.3f} |"
            )
    lines.extend(
        [
            "",
            "| Fixture | S vs D | S vs J | B vs D | B vs J |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for case in fixtures:
        lines.append(
            "| "
            + " | ".join(
                [
                    case["id"],
                    *[
                        summary["fixture_comparisons"][p][case["id"]]
                        for p in ("S-D", "S-J", "B-D", "B-J")
                    ],
                ]
            )
            + " |"
        )
    summary["quality"] = {}
    for title, group in (
        ("Original 18 fixtures", fixtures[:18]),
        ("Three held-out pages", fixtures[18:]),
    ):
        lines.extend(
            [
                "",
                f"## {title}",
                "",
                "Counts cover three cold responses per page. Correct and returned action counts are kept separate. Table scores use the unchanged adapter.",
                "",
                "| Configuration | Required strings found / expected | Excluded / checks | Correct / returned / expected actions | Cells matched / checks |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for e, name in NAMES.items():
            m = [
                rows[r, c["id"], e]["requests"][0]["metrics"]
                for c in group
                for r in (1, 2, 3)
            ]
            values = {
                "strings_found": sum(x["found_strings"] for x in m),
                "strings_expected": sum(x["expected_strings"] for x in m),
                "excluded": sum(
                    x["prohibited_strings"] - len(x["leaked_strings"]) for x in m
                ),
                "exclusion_checks": sum(x["prohibited_strings"] for x in m),
                "actions_correct": sum(x["correct_actions"] for x in m),
                "actions_returned": sum(x["actual_actions"] for x in m),
                "actions_expected": sum(x["expected_actions"] for x in m),
                "cells_matched": sum(
                    sum(cell["matched"] for cell in x["table_cells"]) for x in m
                ),
                "cell_checks": sum(len(x["table_cells"]) for x in m),
            }
            summary["quality"][title + "/" + e] = values
            v = values
            lines.append(
                f"| {name} | {v['strings_found']}/{v['strings_expected']} | {v['excluded']}/{v['exclusion_checks']} | {v['actions_correct']}/{v['actions_returned']}/{v['actions_expected']} | {v['cells_matched']}/{v['cell_checks']} |"
            )
    lines.extend(
        [
            "",
            "## Every returned score",
            "",
            "Each tuple gives strings found / expected, exclusions / checks, correct / returned / expected actions and cells matched / checked. Three tuples appear in round order.",
            "",
            "| Fixture | Mode | Rounds 1 / 2 / 3 |",
            "| --- | --- | --- |",
        ]
    )
    for c in fixtures:
        for e in NAMES:
            values = []
            for r in (1, 2, 3):
                m = rows[r, c["id"], e]["requests"][0]["metrics"]
                q = quality(m)
                values.append(
                    f"{q[0]}/{m['expected_strings']}, {q[1]}/{m['prohibited_strings']}, {m['correct_actions']}/{m['actual_actions']}/{m['expected_actions']}, {sum(x['matched'] for x in m['table_cells'])}/{len(m['table_cells'])}"
                )
            lines.append(f"| {c['id']} | {e} | " + " / ".join(values) + " |")
    summary["raw_sha256"] = hashlib.sha256(data.read_bytes()).hexdigest()
    output.mkdir(exist_ok=True)
    (output / "MATRIX.md").write_text("\n".join(lines) + "\n")
    (output / "audit.json").write_text(json.dumps(summary, indent=2))
    (output / "results.jsonl.gz").write_bytes(gzip.compress(data.read_bytes(), mtime=0))
    print(
        json.dumps(
            {
                k: v
                for k, v in summary.items()
                if k not in ("fixture_comparisons", "quality")
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    analyze(args.data, args.output)
