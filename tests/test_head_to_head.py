"""Controls for the independent, offline black-box comparison."""

import os
import subprocess
import sys

import pytest

from benchmarks.head_to_head.scoring import compare, evaluate, summarize

CASE = {
    "must_appear": ["Stock list", "Details"],
    "must_not_appear": ["unlisted"],
    "actions": [{"label": "Item", "href": "{base}/item"}],
    "table_cells": [
        {"table": 0, "row": 1, "cell": 0, "text": "2"},
        {"table": 0, "row": 0, "cell": 0, "text": "Cost", "colspan": "2"},
    ],
}
BASE = "http://127.0.0.1:8888"


def result(controls, links="No links found."):
    return {
        k: {"content": [{"type": "text", "text": v}]}
        for k, v in {
            "navigate": "Navigated to site",
            "markdown": "# Stock\nlist\n| Cost |\n| --- |\n| 2 |",
            "interactive_elements": controls,
            "links": links,
        }.items()
    }


def test_native_matches_and_exclusion_include_auxiliary_links():
    raw = result(
        'ref=e1-1 a "Item" role=link\nref=e1-2 input "Units" role=textbox',
        '{"text":"Item","href":"/item"}\n{"text":"unlisted","href":"/x"}',
    )
    s = evaluate(CASE, BASE, "D", raw)
    assert (s["found_strings"], s["correct_actions"], s["actual_actions"]) == (1, 1, 2)
    assert s["leaked_strings"] == ["unlisted"]
    assert s["table_cell_fidelity"] == 0.5


def test_missing_controls_distinct_from_empty_or_failed_output():
    raw = result("No interactive elements on this page.")
    assert evaluate(CASE, BASE, "J", raw)["correct_actions"] == 0
    for bad in ("unknown format", 'ref=e1-3 a "Item" role=link'):
        s = evaluate(CASE, BASE, "D", result(bad))
        assert s["correct_actions"] is None and s["action_error"]
    raw["navigate"]["isError"] = True
    assert evaluate(CASE, BASE, "D", raw) is None
    assert evaluate(CASE, BASE, "S", {"success": False}) is None
    assert evaluate(CASE, BASE, "T", {"success": False}) is None
    assert evaluate(CASE, BASE, "P", {"success": False}) is None


def test_ambiguous_href_not_inferred_from_truth():
    raw = result(
        'ref=e1-1 a "Item" role=link',
        '{"text":"Item","href":"/item"}\n{"text":"Item","href":"/other"}',
    )
    assert evaluate(CASE, BASE, "D", raw)["correct_actions"] is None


def test_rust_cli_scores_the_raw_envelope_without_changing_it():
    from copy import deepcopy

    case = {
        **CASE,
        "actions": [*CASE["actions"], {"label": "Name", "href": "", "required": True}],
    }
    pruned = {
        "title": "unlisted",
        "markdown": "Stock list",
        "actions": [
            {"label": "Item", "href": BASE + "/item"},
            {"label": "Name", "href": None, "required": True},
        ],
        "tables": [{"rows": [[{"text": "Cost", "colspan": "2"}], [{"text": "2"}]]}],
    }
    raw = {"success": True, "result": {"status_code": 200, "pruned": pruned}}
    original = deepcopy(raw)
    metrics = evaluate(case, BASE, "R", raw)
    assert raw == original
    assert metrics["found_strings"] == 1 and metrics["leaked_strings"] == ["unlisted"]
    assert metrics["correct_actions"] == 2 and metrics["action_states"][0]["matched"]
    assert metrics["table_cell_fidelity"] == 1
    for failure in (
        {"success": False, "error": {"code": "NETWORK_ERROR"}},
        {"success": True, "result": {"status_code": 404, "pruned": pruned}},
        {"success": True, "result": {"status_code": 200}},
        {"success": True, "result": {"pruned": pruned}},
    ):
        assert evaluate(case, BASE, "R", failure) is None


def test_rust_cli_requires_an_explicit_compiled_binary(tmp_path, monkeypatch, capsys):
    from benchmarks.head_to_head import runner

    argv = ["runner", "obscura", str(tmp_path / "output"), "--engines", "RD"]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit, match="2"):
        runner.main()
    assert "requires --rust-binary" in capsys.readouterr().err
    shim = tmp_path / "shim"
    shim.write_text("#!/usr/bin/env python3\n")
    shim.chmod(0o755)
    monkeypatch.setattr(sys, "argv", [*argv, "--rust-binary", str(shim)])
    with pytest.raises(SystemExit, match="2"):
        runner.main()
    assert "compiled Linux ELF" in capsys.readouterr().err
    assert not (tmp_path / "output").exists()


def test_spread_and_incomplete_warm_samples():
    assert compare([4, 5, 6], [1, 2, 3]) == "loss"
    assert compare([8, 11, 14], [5, 6, 7]) == "noise"
    assert compare([1, 2, 3], [2, 3, 4]) == "noise"
    assert compare([1, 2, None], [4, 5, 6]) == "n/a"
    assert summarize([1] + list(range(1, 21))) == (1, 10.5)
    assert summarize([1] + [2] * 19 + [None]) == (1, None)


def test_result_rows_are_flushed_and_synced(tmp_path, monkeypatch):
    from benchmarks.head_to_head import runner

    path = tmp_path / "results.jsonl"
    synced = []

    def check_sync(fd):
        assert fd == stream.fileno()
        synced.append(path.read_text(encoding="utf-8"))

    monkeypatch.setattr(runner.os, "fsync", check_sync)
    with path.open("w", encoding="utf-8") as stream:
        runner.write_result(stream, {"engine": "P"})
        runner.write_result(stream, {"engine": "T"})
    assert synced == ['{"engine":"P"}\n', '{"engine":"P"}\n{"engine":"T"}\n']


def test_result_sync_failure_stops_the_run(tmp_path, monkeypatch):
    from benchmarks.head_to_head import runner

    def fail_sync(fd):
        raise OSError("sync failed")

    monkeypatch.setattr(runner.os, "fsync", fail_sync)
    with (
        (tmp_path / "results.jsonl").open("x") as stream,
        pytest.raises(OSError, match="sync failed"),
    ):
        runner.write_result(stream, {"engine": "D"})


@pytest.mark.skipif(sys.platform != "linux", reason="Linux observer")
def test_incomplete_pss_cannot_win(monkeypatch):
    from benchmarks.head_to_head import runner

    monitor = runner.Monitor(os.getpid())
    monitor.observe(0)
    peak = monitor.peak
    assert peak and peak["pss_bytes"] > 0
    monkeypatch.setattr(
        runner,
        "process_tree_memory",
        lambda pid: {
            "complete": False,
            "processes": 2,
            "errors": [{"error": "AccessDenied"}],
            "pss_bytes": peak["pss_bytes"] * 2,
        },
    )
    monitor.observe(1)
    assert monitor.peak == peak and not monitor.receipt()["valid"]


@pytest.mark.skipif(sys.platform != "linux", reason="Linux pipes and process groups")
def test_partial_line_times_out_and_process_is_reaped():
    import time

    from benchmarks.head_to_head.runner import cleanup, read_line

    with subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import time; print('x',end='',flush=True);time.sleep(30)",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        start_new_session=True,
    ) as proc:
        try:
            with pytest.raises(TimeoutError):
                read_line(proc.stdout, time.monotonic() + 0.25)
        finally:
            cleanup(proc, 0.1)
        assert proc.poll() is not None
