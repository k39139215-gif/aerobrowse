"""Measure static hints against the registered rendered oracle and held-out pages."""

import argparse
import hashlib
import json
import sys
from contextlib import nullcontext
from pathlib import Path

from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import (
    HELD_OUT,
    ROOT,
    TRUTH,
    cases,
    fixture_servers,
)
from benchmarks.compatibility.metrics import score
from benchmarks.provenance import source_metadata


def summarize(rows):
    groups: dict[str, list[str]] = {
        key: []
        for key in (
            "fetch_failures",
            "flagged_misses",
            "unflagged_misses",
            "flagged_complete",
            "unflagged_complete",
            "wrong_escalation",
            "leaks",
            "invalid_signals",
        )
    }
    for row in rows:
        name, snapshot = row["id"], row["snapshot"]
        if not snapshot.get("success"):
            groups["fetch_failures"].append(name)
            continue
        reasons = snapshot.get("static_incomplete_reasons")
        if not isinstance(reasons, list) or reasons != row.get("expected", reasons):
            groups["invalid_signals"].append(name)
        if not row["escalation_correct"]:
            groups["wrong_escalation"].append(name)
        if row["metrics"]["leaked_strings"]:
            groups["leaks"].append(name)
        kind = "complete" if row["metrics"]["string_recall"] == 1 else "misses"
        groups[("flagged_" if reasons else "unflagged_") + kind].append(name)
    passed = bool(rows) and not any(
        groups[key]
        for key in (
            "fetch_failures",
            "wrong_escalation",
            "leaks",
            "invalid_signals",
        )
    )
    return {"attempts": len(rows), "passed": passed, **groups}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(ROOT / "tests/compatibility"))
    from test_frameworks import server

    held = json.loads(HELD_OUT.read_text())
    pages = {"/" + c["id"]: c["html"] for c in held}
    pages["/sponsor"] = "<p>Sponsor copy</p>"
    report = {
        **source_metadata(ROOT),
        "oracles": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (TRUTH, HELD_OUT)
        },
    }
    with fixture_servers(pages) as base, (output / "results.jsonl").open("x") as stream:
        for group, fixtures in (("matrix", cases()), ("held_out", held)):
            rows = []
            for case in fixtures:
                name = case["id"]
                framework = case.get("framework")
                with (
                    server(framework) if framework else nullcontext(base) as origin,
                    AeroBrowser(
                        default_mode="turbo",
                        policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
                    ) as browser,
                ):
                    snapshot = browser.fetch(
                        origin + ("/" if framework else "/" + name)
                    )
                row = {"group": group, "id": name, "snapshot": snapshot}
                if "expected" in case:
                    row["expected"] = case["expected"]
                if snapshot.get("success"):
                    row["metrics"] = score(
                        {"table_cells": [], **case}, snapshot, origin
                    )
                    row["escalation_correct"] = snapshot.get(
                        "needs_fidelity"
                    ) is case.get("needs_fidelity", False)
                rows.append(row)
                stream.write(json.dumps(row) + "\n")
                stream.flush()
            report[group] = summarize(rows)
    (output / "summary.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))
    return all(
        report[k]["passed"] and report[k]["attempts"] == n
        for k, n in (("matrix", 18), ("held_out", 3))
    )


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
