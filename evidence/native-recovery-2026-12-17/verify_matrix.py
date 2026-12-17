"""Replay the native matrix and retain honest denominators for every result."""

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path


def verify(root, output, binary, historical_root):
    sys.path.insert(0, str(root))
    from benchmarks.compatibility.fixtures import HELD_OUT, cases
    from benchmarks.compatibility.native import analyze, validate_coverage
    from benchmarks.phase2.allocation_profile import sha256, source_receipt

    frozen = json.loads((output.parent / "freeze.json").read_text())
    source = source_receipt(root, frozen)
    rows = [
        json.loads(line) for line in (output / "raw.jsonl").read_text().splitlines()
    ]
    fixtures = cases() + json.loads(HELD_OUT.read_text())
    validate_coverage(rows, [c["id"] for c in fixtures])
    saved = json.loads((output / "summary.json").read_text())
    replay = analyze(rows)
    assert all(saved[key] == value for key, value in replay.items())
    for boundary in ("source_start", "source_end"):
        for key in (
            "verified_files",
            "manifest_files_sha256",
            "source_sha256",
            "commit",
        ):
            assert saved[boundary][key] == source[key]
    assert sha256(binary) == saved["binary_sha256"]
    for path, expected in saved["built_inputs"].items():
        assert sha256(Path(path)) == expected
    original = json.loads((root / "evidence/head-to-head/source.json").read_text())
    retained_inputs = {}
    for name, expected in original["inputs"].items():
        if "tests/compatibility/" in name:
            relative = name[name.index("tests/compatibility/") :]
            current = (root / relative).read_bytes()
            historical = (historical_root / relative).read_bytes()
            assert hashlib.sha256(historical).hexdigest() == expected
            assert current == historical or (
                relative.endswith(".json")
                and current.replace(b"\r\n", b"\n")
                == historical.replace(b"\r\n", b"\n")
                and json.loads(current) == json.loads(historical)
            ), relative
            retained_inputs[relative] = {
                "historical_sha256": expected,
                "current_sha256": hashlib.sha256(current).hexdigest(),
                "identical_bytes": current == historical,
            }
    assert len(retained_inputs) == 6
    totals = {}
    for mode in ("first_response", "ready_snapshot"):
        for group, ids in (
            ("original", {c["id"] for c in cases()}),
            ("held_out", {c["id"] for c in json.loads(HELD_OUT.read_text())}),
        ):
            observations = [
                r[mode]["score"] for r in rows if r["id"] in ids and mode in r
            ]
            totals[mode + "_" + group] = {
                "observations": len(observations),
                "strings_found": sum(v["found_strings"] for v in observations),
                "strings_expected": sum(v["expected_strings"] for v in observations),
                "actions_correct": sum(v["correct_actions"] for v in observations),
                "actions_expected": sum(v["expected_actions"] for v in observations),
                "actions_returned": sum(v["actual_actions"] for v in observations),
                "exclusions_passed": sum(
                    v["prohibited_strings"] - len(v["leaked_strings"])
                    for v in observations
                ),
                "exclusions_expected": sum(
                    v["prohibited_strings"] for v in observations
                ),
                "table_cells_matched": sum(
                    c["matched"] for v in observations for c in v["table_cells"]
                ),
                "table_cells_expected": sum(
                    len(v["table_cells"]) for v in observations
                ),
                "action_states_matched": sum(
                    c["matched"] for v in observations for c in v["action_states"]
                ),
                "action_states_expected": sum(
                    len(v["action_states"]) for v in observations
                ),
            }
    calls = [c for row in rows for c in row["calls"]]
    snapshots = [
        c["response"]
        for c in calls
        if c["response"].get("success") and "markdown" in c["response"]
    ]
    errors = Counter(
        c["response"]["error"]["code"]
        for c in calls
        if c["response"].get("success") is False and "error" in c["response"]
    )
    checks = {
        key: {
            "passed": sum(r[key] for r in rows if key in r),
            "observed": sum(key in r for r in rows),
        }
        for key in (
            "transition_passed",
            "stale_id_error_passed",
            "blocked_destination_error_passed",
            "close_passed",
        )
    }
    import psutil

    identities = set()
    for row in rows:
        receipt = row["cleanup"]
        assert len(receipt["identity_records"]) == receipt["observed_identities"]
        identities.update(
            (item["pid"], item["created_at"]) for item in receipt["identity_records"]
        )
    for pid, birth in identities:
        try:
            assert psutil.Process(pid).create_time() != birth, (pid, birth)
        except psutil.NoSuchProcess:
            pass
    report = {
        "replay_verified": True,
        "matrix_gate_passed": saved["success"],
        "cells": len(rows),
        "public_operations": len(calls),
        "snapshots": len(snapshots),
        "supported_markdown_token_checks": replay["token_checks"],
        "snapshots_with_serialized_output_field": sum(
            "serialized_output" in v for v in snapshots
        ),
        "failures": replay["failures"],
        "historical_article_ad_failures": replay["historical_article_ad_failures"],
        "failed_checks": dict(Counter(v["check"] for v in replay["failures"])),
        "errors": dict(errors),
        "checks": checks,
        "totals": totals,
        "source": source,
        "binary_sha256": saved["binary_sha256"],
        "original_fixture_inputs_verified": retained_inputs,
        "cleanup_cells_with_zero_exit_no_survivors_or_cgroup": sum(
            r["cleanup"]["exit"] == 0
            and not r["cleanup"]["survivors"]
            and not r["cleanup"]["cgroup_left"]
            for r in rows
        ),
        "cleanup_identity_limit": None,
        "cleanup_identities_independently_rechecked": len(identities),
        "receipt_sha256": {
            p.relative_to(output).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(output.rglob("*"))
            if p.is_file()
        },
    }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("historical_root", type=Path)
    args = parser.parse_args()
    result = verify(
        args.root.resolve(), args.output.resolve(), args.binary, args.historical_root
    )
    with args.report.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    print(
        json.dumps({k: v for k, v in result.items() if k != "receipt_sha256"}, indent=2)
    )
