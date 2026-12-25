"""Offline scoring of native snapshot and Obscura 0.2.9 MCP results."""

import json
import re
from collections import defaultdict
from statistics import median
from urllib.parse import urljoin

from benchmarks.compatibility.metrics import score


def summarize(times):
    warm = times[1:]
    return times[0], median(warm) if len(warm) == 20 and None not in warm else None


def compare(a, b):
    """Classify lower-is-better measurements, from AeroBrowse's perspective."""
    if len(a) != 3 or len(b) != 3 or None in a + b:
        return "n/a"
    gap = median(a) - median(b)
    if not gap:
        return "tie"
    if max(min(a), min(b)) <= min(max(a), max(b)) or abs(gap) <= max(
        max(a) - min(a), max(b) - min(b)
    ):
        return "noise"
    return "loss" if gap > 0 else "win"


def actions(controls, links, base):
    if controls == "No interactive elements on this page.":
        return []
    destinations = defaultdict(set)
    if links and links != "No links found.":
        for line in links.splitlines():
            link = json.loads(line)
            destinations[link["text"]].add(urljoin(base, link["href"]))
    found = []
    for line in controls.splitlines():
        match = re.fullmatch(r'ref=\S+ (\S+) ("(?:[^"\\]|\\.)*")(?: .*)?', line)
        if not match:
            raise ValueError("Unknown control description")
        tag, label = match[1], json.loads(match[2])
        href = ""
        if tag == "a":
            choices = destinations[label]
            if len(choices) != 1:
                raise ValueError("Missing or ambiguous link destination")
            href = next(iter(choices))
        found.append({"label": label, "href": href})
    if not found:
        raise ValueError("Missing action list")
    return found


def tables(markdown):
    result = []
    rows: list[list[dict[str, str]]] | None = None
    for line in markdown.splitlines():
        line = line.strip()
        if not line.startswith("|") or not line.endswith("|"):
            rows = None
            continue
        values = [s.strip() for s in re.split(r"(?<!\\)\|", line[1:-1])]
        if all(re.fullmatch(":?-+:?", s) for s in values):
            continue
        if rows is None:
            rows = []
            result.append({"rows": rows})
        rows.append([{"text": s} for s in values])
    return result


def evaluate(case, base, engine, raw):
    oracle = {"table_cells": [], **case}
    if engine == "R":
        # Unwrap turbo-session after timing. Preserve the unmodified wire reply
        # in the receipt, including the CLI's nullable href and flat form flags.
        result = raw.get("result") or {}
        if not raw.get("success") or not 200 <= result.get("status_code", 0) < 400:
            return None
        pruned = result.get("pruned")
        if not isinstance(pruned, dict) or not isinstance(pruned.get("markdown"), str):
            return None
        controls = [
            {
                **action,
                "href": action.get("href") or "",
                "attributes": {"required": action.get("required")},
            }
            for action in pruned.get("actions", [])
        ]
        return score(oracle, {**pruned, "actions": controls, "success": True}, base)
    if engine in ("S", "P", "T", "B", "N", "A"):
        return score(oracle, raw, base) if raw.get("success") else None
    if not raw or any(v.get("isError") or "error" in v for v in raw.values()):
        return None
    parts = {
        name: "\n".join(c["text"] for c in data["content"])
        for name, data in raw.items()
    }
    converted = {
        "success": True,
        "markdown": parts["markdown"],
        "tables": tables(parts["markdown"]),
        # Preserve all native text for the shared scorer's exclusion check.
        "title": list(parts.values()),
    }
    try:
        converted["actions"] = actions(
            parts["interactive_elements"], parts.get("links"), base
        )
    except (KeyError, TypeError, ValueError) as exc:
        result = score(oracle, converted, base)
        for key in (
            "correct_actions",
            "actual_actions",
            "missing_actions",
            "extra_actions",
            "action_precision",
        ):
            result[key] = None
        result["action_error"] = str(exc)
    else:
        result = score(oracle, converted, base)
    result["action_states"] = None  # Not a registered cross-tool metric.
    return result
