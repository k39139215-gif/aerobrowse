"""Explicit denominators and Linux proportional-memory observations."""

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import psutil


def parse_pss(raw):
    lines = [line for line in raw.splitlines() if line.startswith("Pss:")]
    if len(lines) != 1 or not (
        match := re.fullmatch(r"Pss:\s+(\d+)\s+kB\s*", lines[0])
    ):
        raise ValueError("Missing or malformed Pss field")
    return int(match[1]) * 1024


def process_tree_memory(pid):
    parent = psutil.Process(pid)
    members = [parent, *parent.children(recursive=True)]
    readings, errors = [], []
    for process in members:
        try:
            birth = process.create_time()
            pss = parse_pss(Path(f"/proc/{process.pid}/smaps_rollup").read_text())
            rss = process.memory_info().rss
            if not process.is_running() or process.create_time() != birth:
                raise ProcessLookupError("Process changed during observation")
            readings.append(
                {
                    "pid": process.pid,
                    "created_at": birth,
                    "pss_bytes": pss,
                    "rss_bytes": rss,
                }
            )
        except (OSError, ValueError, psutil.Error) as exc:
            errors.append({"pid": process.pid, "error": type(exc).__name__})
    complete = not errors and len(readings) == len(members)
    return {
        "complete": complete,
        "processes": len(members),
        "pss_bytes": sum(r["pss_bytes"] for r in readings) if complete else None,
        "rss_bytes": sum(r["rss_bytes"] for r in readings) if complete else None,
        "members": readings if complete else [],
        "errors": errors,
    }


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def score(case, result, base):
    markdown = " ".join(result.get("markdown", "").split())
    output = json.dumps(
        {key: result.get(key) for key in ("title", "markdown", "actions", "tables")},
        ensure_ascii=False,
    )
    present = [text for text in case["must_appear"] if text in markdown]
    leaked = [text for text in case["must_not_appear"] if text in output]
    expected = Counter(
        (a["label"], a["href"].replace("{base}", base)) for a in case["actions"]
    )
    actual = Counter((a["label"], a.get("href", "")) for a in result.get("actions", []))
    correct = sum((expected & actual).values())
    cell_results = []
    for cell in case["table_cells"]:
        try:
            found = result["tables"][cell["table"]]["rows"][cell["row"]][cell["cell"]]
            matches = all(
                (
                    [h["text"] for h in found["inferred_headers"]]
                    if key == "header_texts"
                    else found[key]
                )
                == value
                for key, value in cell.items()
                if key not in {"table", "row", "cell"}
            )
        except (KeyError, IndexError, TypeError):
            matches = False
        cell_results.append({"expected": cell, "matched": matches})
    states = []
    for wanted in case["actions"]:
        for key in ("disabled", "required"):
            if key in wanted:
                matched_action: dict[str, Any] = next(
                    (
                        a
                        for a in result.get("actions", [])
                        if a["label"] == wanted["label"]
                    ),
                    {},
                )
                value = (
                    matched_action.get("attributes", {}).get(key)
                    if key == "required"
                    else matched_action.get(key)
                )
                states.append(
                    {
                        "label": wanted["label"],
                        "property": key,
                        "matched": value == wanted[key],
                    }
                )
    return {
        "success": result.get("success", False),
        "expected_strings": len(case["must_appear"]),
        "found_strings": len(present),
        "string_recall": ratio(len(present), len(case["must_appear"])),
        "missing_strings": [s for s in case["must_appear"] if s not in present],
        "prohibited_strings": len(case["must_not_appear"]),
        "leaked_strings": leaked,
        "exclusion_precision": ratio(
            len(case["must_not_appear"]) - len(leaked), len(case["must_not_appear"])
        ),
        "expected_actions": sum(expected.values()),
        "actual_actions": sum(actual.values()),
        "correct_actions": correct,
        "action_precision": ratio(correct, sum(actual.values())),
        "missing_actions": list((expected - actual).elements()),
        "extra_actions": list((actual - expected).elements()),
        "table_cells": cell_results,
        "table_cell_fidelity": ratio(
            sum(c["matched"] for c in cell_results), len(cell_results)
        ),
        "action_states": states,
    }
