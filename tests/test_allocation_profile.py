"""Reject allocation receipts with incomplete provenance or unreplayable pages."""

import json
from copy import deepcopy

import pytest

from benchmarks.phase2 import allocation_profile as profile


def test_source_receipt_detects_changed_or_missing_frozen_input(tmp_path):
    source = tmp_path / "engine.py"
    source.write_text("original")
    frozen = {"files": {"engine.py": profile.sha256(source)}}
    receipt = profile.source_receipt(tmp_path, frozen)
    assert receipt["verified_files"] == 1
    assert receipt["manifest_files_sha256"]
    source.write_text("changed")
    with pytest.raises(RuntimeError, match="engine.py"):
        profile.source_receipt(tmp_path, frozen)
    source.unlink()
    with pytest.raises(RuntimeError, match="engine.py"):
        profile.source_receipt(tmp_path, frozen)


def test_page_replay_checks_scorer_actions_states_and_exact_tokens():
    from aerobrowse.tokens import measure, measure_output

    case = {
        "must_appear": ["Public account"],
        "must_not_appear": ["SECRET"],
        "actions": [
            {"label": "Name", "href": "", "required": True},
            {"label": "Disabled", "href": "", "disabled": True},
        ],
        "table_cells": [],
    }
    page = {
        "success": True,
        "title": "Account",
        "markdown": "Public account",
        "actions": [
            {"label": "Name", "attributes": {"required": True}},
            {"label": "Disabled", "disabled": True},
        ],
        "tables": [],
    }
    page.update(measure("<p>Public account</p>", page["markdown"]))
    page.update(measure_output(page))
    result = profile.replay_page(case, page, "http://127.0.0.1:1")
    assert result["scorer_passed"] and result["tokens_passed"]
    for key, value in (
        ("markdown", "Public account SECRET"),
        ("actions", page["actions"][:1]),
        ("extracted_tokens", page["extracted_tokens"] + 1),
        ("serialized_output", {**page["serialized_output"], "tokens": 0}),
    ):
        bad = {**page, key: value}
        with pytest.raises(ValueError):
            profile.replay_page(case, bad, "http://127.0.0.1:1")
    bad = deepcopy(page)
    bad["actions"][0]["attributes"]["required"] = False
    with pytest.raises(ValueError):
        profile.replay_page(case, bad, "http://127.0.0.1:1")


def test_retained_page_rows_require_complete_ordered_coverage(tmp_path):
    rows = [{"request": i, "raw": {"success": True}} for i in range(1, 22)]
    target = tmp_path / "pages.jsonl"
    target.write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert len(profile.page_rows(target, 21)) == 21
    for changed in (rows[:-1], [rows[0], *rows], list(reversed(rows))):
        target.write_text("".join(json.dumps(row) + "\n" for row in changed))
        with pytest.raises(ValueError, match="coverage"):
            profile.page_rows(target, 21)
