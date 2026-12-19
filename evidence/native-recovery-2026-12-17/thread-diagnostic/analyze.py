"""Summarize retained native thread identities without inferring their callers."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def summarize(rows: list[dict], warmup: float = 300) -> dict:
    """Compare consecutive complete identity traces after the measured baseline."""
    ordered = sorted(rows, key=lambda row: row["elapsed_seconds"])
    measured = [row for row in ordered if row["elapsed_seconds"] >= warmup]
    incomplete = sum(
        row.get("thread_trace_complete") is not True
        or len(row.get("thread_details", [])) != row["threads"]
        for row in ordered
    )
    changes = []
    previous = None
    for row in measured:
        complete = (
            row.get("thread_trace_complete") is True
            and len(row.get("thread_details", [])) == row["threads"]
        )
        if not complete:
            previous = None
            continue
        if previous is not None:
            before = {item["tid"]: item for item in previous["thread_details"]}
            after = {item["tid"]: item for item in row["thread_details"]}
            added = [after[tid] for tid in sorted(after.keys() - before.keys())]
            removed = [before[tid] for tid in sorted(before.keys() - after.keys())]
            if added or removed or previous["threads"] != row["threads"]:
                changes.append(
                    {
                        "elapsed_seconds": row["elapsed_seconds"],
                        "before": previous["threads"],
                        "after": row["threads"],
                        "added": added,
                        "removed": removed,
                    }
                )
        previous = row
    return {
        "samples": len(ordered),
        "measured_samples": len(measured),
        "baseline_threads": measured[0]["threads"] if measured else None,
        "post_warmup_counts": sorted({row["threads"] for row in measured}),
        "post_warmup_changes": changes,
        "incomplete_samples": incomplete,
        "all_traces_complete": incomplete == 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("samples", type=Path)
    parser.add_argument("--warmup", type=float, default=300)
    args = parser.parse_args()
    rows = [
        json.loads(line)
        for line in args.samples.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    print(json.dumps(summarize(rows, args.warmup), indent=2))


if __name__ == "__main__":
    main()
