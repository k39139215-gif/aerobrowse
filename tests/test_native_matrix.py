"""A native matrix must retain failures and reject incomplete replay."""

import pytest

from benchmarks.compatibility import native


def test_native_cleanup_retains_process_birth_identities(tmp_path):
    import subprocess
    import sys

    import psutil

    peer = native.NativeSession.__new__(native.NativeSession)
    peer.process = subprocess.Popen(
        [sys.executable, "-c", "import sys; sys.stdin.read()"],
        stdin=subprocess.PIPE,
    )
    birth = psutil.Process(peer.process.pid).create_time()
    peer.identities = {(peer.process.pid, birth)}
    peer.log = (tmp_path / "stderr.txt").open("xb")
    peer.cgroup = tmp_path / "removed-cgroup"
    result = peer.close()
    assert result["exit"] == 0 and not result["survivors"]
    assert result["identity_records"] == [
        {"pid": peer.process.pid, "created_at": birth}
    ]


def test_native_scoring_rejects_missing_tables_and_incorrect_action_state():
    case = {
        "must_appear": ["Public balance"],
        "must_not_appear": ["SECRET"],
        "actions": [{"label": "Name", "href": "", "required": True}],
        "table_cells": [{"table": 0, "row": 0, "cell": 0, "text": "42"}],
    }
    page = {
        "success": True,
        "markdown": "Public balance",
        "actions": [{"label": "Name", "attributes": {"required": True}}],
        "tables": [{"rows": [[{"text": "42"}]]}],
    }
    assert native.scored(case, page, "http://127.0.0.1:1")["passed"]
    assert not native.scored(case, {**page, "tables": []}, "http://127.0.0.1:1")[
        "passed"
    ]
    assert not native.scored(
        case, {**page, "actions": [{"label": "Name"}]}, "http://127.0.0.1:1"
    )["passed"]
    assert not native.scored(case, {**page, "title": "SECRET"}, "http://127.0.0.1:1")[
        "passed"
    ]


def test_native_coverage_rejects_missing_duplicate_and_unordered_cells():
    rows = [{"round": r, "id": name} for r in range(1, 4) for name in ("a", "b")]
    native.validate_coverage(rows, ["a", "b"])
    for incomplete in (rows[:-1], [rows[0], *rows], list(reversed(rows))):
        with pytest.raises(ValueError, match="coverage"):
            native.validate_coverage(incomplete, ["a", "b"])


def test_native_analysis_recomputes_scores_from_retained_raw_responses():
    case = {
        "must_appear": ["Public"],
        "must_not_appear": [],
        "actions": [],
        "table_cells": [],
    }
    response = {
        "id": 1,
        "success": True,
        "markdown": "Public",
        "actions": [],
        "tables": [],
    }
    result = native.scored(case, response, "http://127.0.0.1:1")
    row = {
        "id": "sample",
        "round": 1,
        "base": "http://127.0.0.1:1",
        "first_response": result,
        "first_response_id": 1,
        "ready_snapshot": result,
        "ready_snapshot_id": 1,
        "calls": [{"response": response}],
        "cleanup": {"exit": 0, "survivors": [], "cgroup_left": False},
    }
    altered = {**row, "calls": [{"response": {**response, "markdown": "Missing"}}]}
    with pytest.raises(ValueError, match="raw response replay"):
        native.analyze([altered], {"sample": case})


def test_only_the_recorded_sponsor_exclusion_is_historical():
    case = {
        "must_appear": ["Article"],
        "must_not_appear": ["Sponsor copy"],
        "actions": [],
        "table_cells": [],
    }

    def result(markdown):
        page = {
            "id": 1,
            "success": True,
            "markdown": markdown,
            "actions": [],
            "tables": [],
            "extracted_tokens": len(
                native.independent_encoding().encode(markdown, disallowed_special=())
            ),
        }
        score = native.scored(case, page, "http://127.0.0.1:1")
        return {
            "id": "article-ad",
            "round": 1,
            "base": "http://127.0.0.1:1",
            "first_response": score,
            "first_response_id": 1,
            "ready_snapshot": score,
            "ready_snapshot_id": 1,
            "calls": [{"request": {"id": 1}, "response": page}],
            "cleanup": {"exit": 0, "survivors": [], "cgroup_left": False},
        }

    historical = native.analyze([result("Article Sponsor copy")], {"article-ad": case})
    assert (
        historical["success"] and len(historical["historical_article_ad_failures"]) == 2
    )
    missing = native.analyze([result("Sponsor copy")], {"article-ad": case})
    assert not missing["success"]
