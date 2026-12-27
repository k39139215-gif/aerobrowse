"""Replay saved M2 evidence offline. This never starts the experimental engine."""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from statistics import median


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def json_value(value):
    return json.loads(json.dumps(value))


def verify(source, evidence, output):
    sys.path.insert(0, str(source))
    sys.path.insert(0, str(source / "evidence/cold-start"))
    from equivalence import audit_page, count, encoder

    from benchmarks.compatibility.fixtures import cases
    from benchmarks.compatibility.metrics import score
    from benchmarks.provenance import source_metadata

    folder = evidence / "m2"
    capture = json.loads((folder / "capture.json").read_text())
    summary = json.loads((folder / "summary.json").read_text())
    rows = [
        json.loads(line) for line in (folder / "raw.jsonl").read_text().splitlines()
    ]
    truth = {case["id"]: case for case in cases()}
    required = {"react", "vue", "angular"} | {
        f"{name}-{rendering}"
        for name in ("forms", "tables", "lazy", "routing")
        for rendering in ("ssr", "csr")
    }
    assert len(rows) == len(required) == 11
    assert {row["fixture"] for row in rows} == required
    assert source_metadata(source) == summary["source"]
    verified_hashes = {}
    for relative, expected in summary["input_sha256"].items():
        actual = digest(source / relative)
        assert actual == expected, relative
        verified_hashes[relative] = actual
    for name in ("react", "vue", "angular"):
        relative = f"tests/compatibility/{name}/dist/app.js"
        previous = Path("/var/tmp/aero-verification-20261216/after") / relative
        assert digest(previous) == verified_hashes[relative], relative
    archived = 0
    for relative, metadata in capture["original_files"].items():
        if relative.startswith("m2/") or relative in {
            "m2.exit",
            "m2-driver.txt",
            "build-host-final.txt",
            "pre-matrix-checks.txt",
        }:
            assert digest(folder / Path(relative).name) == metadata["sha256"]
            archived += 1
    for item in capture["experiment_sources"]:
        assert digest(source / item["path"]) == item["linux_sha256"]
        assert digest(folder / "source-snapshot" / item["path"]) == item["linux_sha256"]
        assert item["equal_after_crlf_normalization"]
    enc = encoder()
    accepted_tokens = 0
    rejected_tokens = 0
    transitions = 0
    accepted_hidden = 0
    observed_hidden = 0
    totals = Counter()
    inventory = []
    replay = []
    for row in rows:
        case = truth[row["fixture"]]
        page = row["page"]
        current = score(case, page, row["base"])
        assert json_value(current) == row["score"], row["fixture"]
        transition_passed = False
        if (change := case.get("transition")) and (
            transitioned := row.get("transition")
        ):
            transition_passed = bool(
                transitioned["success"]
                and all(s in transitioned["markdown"] for s in change["must_appear"])
                and transitioned["url"].endswith(change["url_path"])
            )
            assert transition_passed == row["transition_passed"]
        passed = bool(
            current["success"]
            and current["found_strings"] == current["expected_strings"]
            and not current["leaked_strings"]
            and not current["missing_actions"]
            and not current["extra_actions"]
            and all(cell["matched"] for cell in current["table_cells"])
            and all(state["matched"] for state in current["action_states"])
            and (not case.get("transition") or transition_passed)
        )
        assert passed == row["passed"], row["fixture"]
        totals["passed"] += passed
        if passed:
            for name in ("found_strings", "correct_actions"):
                totals[name] += current[name]
            totals["table_cells"] += len(current["table_cells"])
            totals["action_states"] += len(current["action_states"])
        stages = [("initial", page)]
        if "transition" in row:
            stages.append(("transition", row["transition"]))
            transitions += 1
        attempts = []
        for stage, result in stages:
            token_count, byte_count = count(enc, result)
            assert (token_count, byte_count) == (
                result["serialized_output"]["tokens"],
                result["serialized_output"]["bytes"],
            )
            assert (
                len(enc.encode(result["markdown"], disallowed_special=()))
                == result["extracted_tokens"]
            )
            if passed:
                audit_page(result, enc)
                accepted_tokens += 1
            else:
                rejected_tokens += 1
            projected = json.dumps(
                {k: result.get(k) for k in ("title", "markdown", "actions", "tables")},
                ensure_ascii=False,
            )
            leaked = [value for value in case["must_not_appear"] if value in projected]
            assert not leaked
            observed_hidden += len(case["must_not_appear"])
            if passed:
                accepted_hidden += len(case["must_not_appear"])
            missing = Counter(
                entry["api"]
                for entry in result["diagnostics"]
                if entry["kind"] == "missing_property"
            )
            exceptions = [
                entry
                for entry in result["diagnostics"]
                if entry["kind"] != "missing_property"
            ]
            reference_errors = sorted(
                {
                    name
                    for entry in exceptions
                    for name in re.findall(
                        r"ReferenceError: '([^']+)' is not defined",
                        entry.get("message", ""),
                    )
                }
            )
            attempts.append(
                {
                    "stage": stage,
                    "missing_property_paths": dict(missing),
                    "unresolved_identifiers_from_exceptions": reference_errors,
                    "other_diagnostics": exceptions,
                }
            )
        inventory.append({"fixture": row["fixture"], "stages": attempts})
        replay.append(
            {
                "fixture": row["fixture"],
                "passed": passed,
                "page_success_flag": page["success"],
                "strings": [current["found_strings"], current["expected_strings"]],
                "actions": [current["correct_actions"], current["expected_actions"]],
                "table_cells": len(current["table_cells"]),
                "transition_passed": transition_passed
                if case.get("transition")
                else None,
            }
        )
    failures = [row["fixture"] for row in replay if not row["passed"]]
    assert summary["passed"] == totals["passed"] == 8
    assert summary["failed"] == failures == ["react", "vue", "angular"]
    assert summary["verdict"] == "NO-GO"
    assert not summary["m3_started"] and not summary["m4_started"]
    assert (folder / "m2.exit").read_text().strip() == "1"
    assert all((folder / f"{name}.stderr").stat().st_size == 0 for name in required)
    assert "53 passed, 1 skipped" in (folder / "pre-matrix-checks.txt").read_text()
    comparison = json.loads((evidence / "engine-comparison.json").read_text())
    assert (evidence / "engine-comparison.exit").read_text().strip() == "0"
    assert len(comparison["runs"]) == 10 and comparison["errors"] == 0
    expected_order = [
        (round_number, name)
        for round_number in range(1, 6)
        for name in (
            ("quickjs", "v8-node") if round_number % 2 else ("v8-node", "quickjs")
        )
    ]
    assert [(r["round"], r["engine"]) for r in comparison["runs"]] == expected_order
    for row in comparison["runs"]:
        assert row["exit"] == 0 and row["verified_arithmetic"] == 42
        assert len(row["samples"]) == len(row["idle_tree_pss"]) == 3
        assert [sum(p["pss"] for p in s) for s in row["samples"]] == row[
            "idle_tree_pss"
        ]
    for name, group_summary in comparison["summaries"].items():
        group = [r for r in comparison["runs"] if r["engine"] == name]
        for key, values in (
            ("startup_ms", [r["startup_ms_including_wrapper"] for r in group]),
            ("idle_tree_pss_bytes", [median(r["idle_tree_pss"]) for r in group]),
        ):
            assert group_summary[key] == {
                "median": median(values),
                "minimum": min(values),
                "maximum": max(values),
            }
        assert group_summary["executable_and_linked_bytes"] == sum(
            binary["bytes"] for binary in comparison["binaries"][name]
        )
    limitations = [
        "No engine or fixture workload was rerun during replay.",
        "Original source HTML is absent from M2 raw rows, so original-token counts cannot be independently recounted.",
        "Failed pages have verified serialized and Markdown counts without being accepted as compatible.",
        "Absent properties include optional reads, framework private fields and facade dispatch reads.",
        "First errors can mask later API requirements and direct unproxied global reads may not be logged.",
        "The Angular page success flag is true despite a console error and zero required content.",
        "Post-run cleanup is a single observation, not the registered 200-cycle lifecycle test.",
    ]
    result = {
        "offline_replay_passed": True,
        "acceptance_verdict": summary["verdict"],
        "cases": len(rows),
        "passed": totals["passed"],
        "failed": failures,
        "accepted_initial_totals": dict(totals),
        "routing_transitions_verified": transitions,
        "accepted_output_token_audits": accepted_tokens,
        "rejected_output_count_checks": rejected_tokens,
        "hidden_assertions_on_accepted_outputs": accepted_hidden,
        "hidden_assertions_on_all_observed_outputs": observed_hidden,
        "hidden_leaks": 0,
        "archived_receipt_hashes": archived,
        "frozen_input_hashes": verified_hashes,
        "framework_builds_match_prior_export": True,
        "experiment_source_files_verified": len(capture["experiment_sources"]),
        "candidate_runs_replayed": len(comparison["runs"]),
        "cases_replayed": replay,
        "limitations": limitations,
    }
    for filename, value in (
        ("verification.json", result),
        ("observed-apis.json", inventory),
    ):
        with (output / filename).open("x") as stream:
            json.dump(value, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    arguments = parser.parse_args()
    verify(arguments.source, arguments.evidence, arguments.output)
