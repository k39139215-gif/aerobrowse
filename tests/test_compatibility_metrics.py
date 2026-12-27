"""Measurement failures must not become successful partial memory sums."""

import subprocess
import sys
from pathlib import Path

import pytest


def test_pss_reads_exact_field_and_refuses_missing_or_wrong_units():
    from benchmarks.compatibility.metrics import parse_pss

    assert parse_pss("Rss: 200 kB\nPss: 75 kB\nPss_Anon: 30 kB\n") == 76800
    for raw in (
        "Rss: 20 kB\n",
        "Pss: 4 MB\n",
        "Pss: -1 kB\n",
        "Pss: 1 kB\nPss: 2 kB\n",
    ):
        with pytest.raises(ValueError):
            parse_pss(raw)


def test_scores_preserve_missing_extra_and_leaked_content():
    from benchmarks.compatibility.metrics import score

    case = {
        "must_appear": ["One", "Two"],
        "must_not_appear": ["SECRET", "HIDDEN"],
        "actions": [{"label": "Open", "href": "{base}/x"}],
        "table_cells": [],
    }
    result = {
        "success": True,
        "markdown": "One SECRET",
        "actions": [
            {"label": "Open", "href": "http://example.test/x"},
            {"label": "Extra", "href": ""},
        ],
        "tables": [],
    }
    got = score(case, result, "http://example.test")
    assert got["string_recall"] == 0.5
    assert got["exclusion_precision"] == 0.5
    assert got["correct_actions"] == 1 and got["actual_actions"] == 2
    assert got["action_precision"] == 0.5
    assert got["table_cell_fidelity"] is None


@pytest.mark.skipif(sys.platform != "linux", reason="Linux smaps_rollup")
def test_pss_covers_live_child_and_rejects_partial_sum(monkeypatch):
    import psutil

    from benchmarks.compatibility.metrics import process_tree_memory

    child = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import time; print('ready',flush=True); time.sleep(30)",
        ],
        stdout=subprocess.PIPE,
    )
    try:
        assert child.stdout.readline() == b"ready\n"
        row = process_tree_memory(psutil.Process().pid)
        assert row["complete"] and row["pss_bytes"] > 0
        assert child.pid in [p["pid"] for p in row["members"]]
        assert row["pss_bytes"] == sum(p["pss_bytes"] for p in row["members"])
        read = Path.read_text

        def denied(path, *args, **kwargs):
            if str(path) == f"/proc/{child.pid}/smaps_rollup":
                raise PermissionError("test denial")
            return read(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", denied)
        incomplete = process_tree_memory(psutil.Process().pid)
        assert not incomplete["complete"] and incomplete["pss_bytes"] is None
        assert incomplete["errors"] == [{"pid": child.pid, "error": "PermissionError"}]
    finally:
        child.terminate()
        child.wait(timeout=5)
        child.stdout.close()


def test_signal_counts_keep_failed_fetches_out_of_recall():
    from benchmarks.compatibility.static import summarize

    rows = [{"id": "failed", "snapshot": {"success": False}}]
    for name, hints, recall in [
        ("partial", ["iframe", "custom_element"], 0.5),
        ("late", [], 0),
        ("complete", ["iframe"], 1),
        ("plain", [], 1),
    ]:
        rows.append(
            {
                "id": name,
                "snapshot": {"success": True, "static_incomplete_reasons": hints},
                "metrics": {"string_recall": recall, "leaked_strings": []},
                "escalation_correct": True,
            }
        )
    result = summarize(rows)
    assert result["fetch_failures"] == ["failed"]
    assert result["flagged_misses"] == ["partial"]
    assert result["unflagged_misses"] == ["late"]
    assert result["flagged_complete"] == ["complete"]
    assert result["unflagged_complete"] == ["plain"]
    assert not result["passed"]
