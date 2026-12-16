"""Replay archived PSS peaks without starting a browser or assigning missing roles."""

import csv
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
RAW = ROOT / "evidence/head-to-head/results.jsonl.gz"
MIB = 1024**2


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summary(values):
    return {
        "median_bytes": median(values),
        "minimum_bytes": min(values),
        "maximum_bytes": max(values),
    }


def write_json(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def write_csv(name, rows):
    with (OUT / name).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    preserved = json.loads(
        (ROOT / "evidence/head-to-head/cold-2026-12-16/verification.json").read_bytes()
    )["preserved_original_files"]
    assert len(preserved) == 27
    for name, expected in preserved.items():
        assert digest(ROOT / name) == expected, name
    original = json.loads((RAW.parent / "RECEIPTS.json").read_bytes())
    assert digest(RAW) == original[RAW.name]
    with gzip.open(RAW, "rt", encoding="utf-8") as stream:
        all_rows = [json.loads(line) for line in stream]
    assert len(all_rows) == 252
    assert len({(r["id"], r["engine"], r["round"]) for r in all_rows}) == 252
    rows = [(i, r) for i, r in enumerate(all_rows, 1) if r["engine"] == "B"]
    assert len(rows) == 63
    counts = Counter(r["id"] for _, r in rows)
    assert len(counts) == 21 and set(counts.values()) == {3}
    assert {r["round"] for _, r in rows} == {1, 2, 3}
    cells, processes, rank_values = [], [], {i: [] for i in range(1, 16)}
    for line, row in rows:
        memory, peak = row["memory"], row["memory"]["peak"]
        assert memory["valid"] and peak["complete"]
        assert not memory["incomplete"] and not memory["errors"] and not peak["errors"]
        assert memory["processes"] == peak["processes"] == len(peak["members"]) == 15
        assert len(row["requests"]) == 21 and row["exit"] == 0
        assert not row["survivors"] and not row["wrapper_cgroup_left"]
        assert not row.get("transport_failure")
        members = peak["members"]
        assert all(
            set(p) == {"pid", "created_at", "pss_bytes", "rss_bytes"} for p in members
        )
        assert sum(p["pss_bytes"] for p in members) == peak["pss_bytes"] > 0
        assert sum(p["rss_bytes"] for p in members) == peak["rss_bytes"]
        observed = {tuple(identity) for identity in memory["observed"]}
        assert all((p["pid"], p["created_at"]) in observed for p in members)
        ordered = sorted(members, key=lambda p: (-p["pss_bytes"], p["pid"]))
        ranks = {p["pid"]: i for i, p in enumerate(ordered, 1)}
        root = members[0]["pss_bytes"]
        cells.append(
            {
                "jsonl_line": line,
                "fixture": row["id"],
                "round": row["round"],
                "started_utc": row["started"],
                "request_index_at_peak": peak["request"],
                "recorded_observations": memory["samples"],
                "tree_pss_bytes": peak["pss_bytes"],
                "root_pss_bytes": root,
                "descendants_pss_bytes": peak["pss_bytes"] - root,
                "process_count": 15,
                "known_role_count": 1,
                "unknown_role_count": 14,
            }
        )
        for index, member in enumerate(members, 1):
            rank = ranks[member["pid"]]
            rank_values[rank].append(member["pss_bytes"])
            processes.append(
                {
                    "jsonl_line": line,
                    "fixture": row["id"],
                    "round": row["round"],
                    "member_index": index,
                    "role": "Python direct-engine worker"
                    if index == 1
                    else "Unknown descendant",
                    "role_evidence": "collector root and frozen worker entrypoint"
                    if index == 1
                    else "no command line or parent identifier archived",
                    **member,
                    "pss_rank_in_cell": rank,
                }
            )
    chosen = sorted(cells, key=lambda r: r["tree_pss_bytes"])[31]
    chosen_members = [p for p in processes if p["jsonl_line"] == chosen["jsonl_line"]]
    assert sum(p["pss_bytes"] for p in chosen_members) == chosen["tree_pss_bytes"]
    assert len(processes) == 945
    largest_four = sum(
        sorted((p["pss_bytes"] for p in chosen_members), reverse=True)[:4]
    )
    small = [p for p in chosen_members if p["pss_bytes"] < 2 * MIB]
    result = {
        "analysis_date": "2026-12-16",
        "measurement_date": "2026-12-13",
        "input": RAW.relative_to(ROOT).as_posix(),
        "input_sha256": digest(RAW),
        "total_archived_cells": 252,
        "fidelity_cells": 63,
        "fixtures": 21,
        "rounds": 3,
        "recorded_fidelity_observations": sum(
            c["recorded_observations"] for c in cells
        ),
        "recomputed_complete_peaks": 63,
        "recomputed_member_readings": len(processes),
        "process_count_at_every_peak_and_observed_maximum": 15,
        "unknown_roles_per_peak": 14,
        "tree_pss": summary([c["tree_pss_bytes"] for c in cells]),
        "root_pss_at_tree_peak": summary([c["root_pss_bytes"] for c in cells]),
        "descendants_pss_at_tree_peak": summary(
            [c["descendants_pss_bytes"] for c in cells]
        ),
        "representative_selection": "actual cell at the median of 63 tree PSS peaks",
        "representative": chosen,
        "representative_members": chosen_members,
        "representative_concentration": {
            "largest_four_pss_bytes": largest_four,
            "largest_four_percent": 100 * largest_four / chosen["tree_pss_bytes"],
            "below_2_mib_count": len(small),
            "below_2_mib_pss_bytes": sum(p["pss_bytes"] for p in small),
            "below_2_mib_percent": 100
            * sum(p["pss_bytes"] for p in small)
            / chosen["tree_pss_bytes"],
        },
        "per_cell_size_ranks": {str(i): summary(v) for i, v in rank_values.items()},
        "preserved_original_files": preserved,
        "limitations": [
            "Only the peak member list and aggregate sampling counters were retained per cell.",
            "Size ranks do not establish roles or cross-cell process identities.",
            "Individual PSS observations are sequential reads and can miss transient peaks.",
            "This is the December 13 direct-engine tree, excluding the supervised SDK worker.",
        ],
    }
    write_json("analysis.json", result)
    write_csv("cells.csv", cells)
    write_csv("processes.csv", processes)
    lines = [
        "# Archived Fidelity memory breakdown",
        "",
        "The actual median cell is forms-ssr, round 2, at request index 20.",
        "All values below belong to that one complete observation.",
        "MiB is 1,048,576 bytes. A count of one denotes one archived process.",
        "",
        "| Member | PID | Role supported by archive | Count | PSS bytes | PSS MiB |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for p in chosen_members:
        lines.append(
            f"| {p['member_index']} | {p['pid']} | {p['role']} | 1 | "
            f"{p['pss_bytes']:,} | {p['pss_bytes'] / MIB:.6f} |"
        )
    lines += [
        f"| Total | — | One known root and 14 unknown descendants | 15 | {chosen['tree_pss_bytes']:,} | {chosen['tree_pss_bytes'] / MIB:.6f} |",
        "",
        "The CSV retains PID plus creation time for every member of all 63 cells.",
        "A member index is archive order. It is not a stable role between cells.",
        "",
        "| Role supported by evidence | Count in this tree | PSS MiB |",
        "| --- | --- | --- |",
        f"| Python direct-engine worker | 1 | {chosen['root_pss_bytes'] / MIB:.6f} |",
        f"| Unknown descendants | 14 | {chosen['descendants_pss_bytes'] / MIB:.6f} |",
        "",
        "## All 63 cells by PSS rank",
        "",
        "Ranks are descending PSS within each separate tree. They do not identify",
        "browser roles. These per-rank medians cannot be added to reconstruct the",
        "median tree, because the medians can come from different cells.",
        "",
        "| Size rank | Observations | Median MiB | Minimum–maximum MiB |",
        "| --- | --- | --- | --- |",
    ]
    for rank, values in rank_values.items():
        lines.append(
            f"| {rank} | {len(values)} | {median(values) / MIB:.6f} | "
            f"{min(values) / MIB:.6f}–{max(values) / MIB:.6f} |"
        )
    lines += [
        "",
        "## Per-cell peaks",
        "",
        "| Fixture | Round | JSONL line | Peak PSS MiB | Processes |",
        "| --- | --- | --- | --- | --- |",
    ]
    for cell in sorted(cells, key=lambda c: (c["fixture"], c["round"])):
        lines.append(
            f"| {cell['fixture']} | {cell['round']} | {cell['jsonl_line']} | "
            f"{cell['tree_pss_bytes'] / MIB:.6f} | 15 |"
        )
    (OUT / "BREAKDOWN.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for name, expected in preserved.items():
        assert digest(ROOT / name) == expected, name
    print(
        json.dumps(
            {
                "cells": 63,
                "members": len(processes),
                "tree_pss_bytes": result["tree_pss"],
                "representative": chosen,
                "original_files_preserved": 27,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
