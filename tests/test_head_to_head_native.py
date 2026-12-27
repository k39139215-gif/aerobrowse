"""Native-session cold rows use the same compatibility scorer."""

import time

from benchmarks.head_to_head import runner


def test_native_session_result_is_scored_as_structured_output():
    case = {
        "must_appear": ["Account balance 42"],
        "must_not_appear": ["PRIVATE_VALUE"],
        "actions": [{"label": "Open report", "href": "{base}/report"}],
        "table_cells": [],
    }
    result = {
        "success": True,
        "title": "Owned fixture",
        "markdown": "Account balance 42",
        "actions": [{"label": "Open report", "href": "http://fixture/report"}],
        "tables": [],
    }

    scored = runner.evaluate(case, "http://fixture", "A", result)

    assert scored["success"]
    assert scored["found_strings"] == 1
    assert scored["correct_actions"] == 1
    assert scored["leaked_strings"] == []


def test_native_session_request_uses_correlated_navigation_id(monkeypatch):
    sent = []
    reply = {"id": 1, "success": True, "markdown": "fixture"}
    monkeypatch.setattr(runner, "send", lambda _proc, value: sent.append(value))
    monkeypatch.setattr(runner, "read_line", lambda _stream, _deadline: reply)
    process = type("Process", (), {"stdin": object(), "stdout": object()})()

    response = runner.request(
        process, "N", "http://127.0.0.1/owned", 0, time.monotonic() + 1, {}
    )

    assert response is reply
    assert sent == [
        {
            "id": 1,
            "operation": "navigate",
            "url": "http://127.0.0.1/owned",
        }
    ]
