"""Replay exact token audits and existing fixture scores without a browser."""

import gzip
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from statistics import median

from benchmarks.compatibility.fixtures import cases
from benchmarks.head_to_head.scoring import evaluate

HERE = Path(__file__).resolve().parent


def rows(name):
    with gzip.open(HERE / name, "rt", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def run():
    sys.path.insert(0, str(HERE.parent / "cold-start"))
    from equivalence import audit_page, encoder, normalized

    enc = encoder()
    role_requests = 0
    truth = {case["id"]: case for case in cases()}
    for row in rows("roles/raw.jsonl.gz"):
        case = truth[row["fixture"]]
        base = row["url"].split("/", 3)[:3]
        for request in row["requests"]:
            audit_page(request["raw"], enc)
            score = evaluate(case, "/".join(base), "B", request["raw"])
            assert score == request["score"]
            assert not any(
                score[key]
                for key in (
                    "missing_strings",
                    "leaked_strings",
                    "missing_actions",
                    "extra_actions",
                )
            )
            assert all(state["matched"] for state in score["action_states"])
            role_requests += 1
    assert role_requests == 378

    cpu = rows("cpu/raw.jsonl.gz")
    summary = json.loads((HERE / "cpu/summary.json").read_bytes())
    canonical = None
    cpu_requests = 0
    assert len(cpu) == 10
    assert len({(r["round"], r["arm"]) for r in cpu}) == 10
    for row in cpu:
        assert len(row["rows"]) == row["server_requests"] == 31
        assert row["remaining_children"] == 0 and row["group_removed"]
        for request in row["rows"]:
            page = request["page"]
            audit_page(page, enc)
            assert "Owned account balance 42" in page["markdown"]
            assert "PRIVATE_HIDDEN" not in json.dumps(page)
            assert [a["label"] for a in page["actions"]] == [
                "Name",
                "Save",
                "Report",
            ]
            comparable = normalized(page, enc)
            comparable["url"] = "owned://cpu-accounting"
            comparable.pop("serialized_output")
            if canonical is None:
                canonical = comparable
            assert comparable == canonical
            cpu_requests += 1
    assert cpu_requests == sum(r["server_requests"] for r in cpu) == 310
    for arm in ("before", "after"):
        group = [r for r in cpu if r["arm"] == arm]
        values = {
            "cold_sdk_ms": [r["rows"][0]["call_ms"] for r in group],
            "cold_launch_ms": [
                r["rows"][0]["launch_to_first_result_ms"] for r in group
            ],
            "warm_sdk_ms": [median(p["call_ms"] for p in r["rows"][1:]) for r in group],
            "resource_check_us": [
                median(r["micro_us_per_resource_check"]) for r in group
            ],
        }
        for metric, samples in values.items():
            assert summary["comparisons"][metric][arm] == {
                "rounds": samples,
                "median": median(samples),
                "minimum": min(samples),
                "maximum": max(samples),
            }
    junit = {}
    for name, expected in (
        ("windows/windows.xml", 6),
        ("mcp/comparison.xml", 1),
        ("validation/classifier-green.xml", 4),
    ):
        document = ET.parse(HERE / name).getroot()
        tests = list(document.iter("testcase"))
        assert len(tests) == expected
        assert all(
            not any(
                test.find(tag) is not None for tag in ("error", "failure", "skipped")
            )
            for test in tests
        )
        junit[name] = {"passed": expected, "failed": 0, "skipped": 0}
    print(
        json.dumps(
            {
                "passed": True,
                "process_role_token_and_score_audits": role_requests,
                "cpu_token_and_equivalence_audits": cpu_requests,
                "cpu_server_requests": cpu_requests,
                "cpu_metric_summaries_recomputed": 8,
                "junit_receipts": junit,
                "allocation_raw_output_audit": "unavailable; raw pages not retained",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    run()
