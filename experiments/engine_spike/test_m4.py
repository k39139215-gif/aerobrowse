import json
import sys
from contextlib import contextmanager

import pytest

from aerobrowse.errors import AeroError
from experiments.engine_spike import m4_measure
from experiments.engine_spike.runtime import LIBRARY


def test_measurement_schedule_is_three_ordered_rounds_of_registered_cases():
    schedule = m4_measure.schedule()
    assert len(schedule) == 51
    assert [round_number for round_number, _, _ in schedule] == [
        round_number for round_number in range(1, 4) for _ in range(17)
    ]
    assert len({(round_number, case["id"]) for round_number, case, _ in schedule}) == 51
    assert [case["id"] for _, case, _ in schedule[:17]] == [
        "react",
        "vue",
        "angular",
        "same-frame-ssr",
        "same-frame-csr",
        "cross-frame-ssr",
        "cross-frame-csr",
        "shadow-ssr",
        "shadow-csr",
        "forms-ssr",
        "forms-csr",
        "lazy-ssr",
        "lazy-csr",
        "routing-ssr",
        "routing-csr",
        "tables-ssr",
        "tables-csr",
    ]


def test_cycle_gate_accepts_flat_counts_and_rejects_any_drift():
    assert m4_measure.cycle_gate([{"threads": 4, "processes": 1, "fds": 7}] * 201)[
        "passed"
    ]
    changed = [{"threads": 4, "processes": 1, "fds": 7}] * 101
    changed += [{"threads": 5, "processes": 1, "fds": 7}] * 100
    assert not m4_measure.cycle_gate(changed)["passed"]


def test_m4_rejects_rows_without_the_complete_registered_gate():
    incomplete = {"latency_ms": 12.0, "peak_pss_bytes": 100, "processes": 1}
    invalid = {"latency_ms": None, "peak_pss_bytes": None, "processes": None}
    assert not m4_measure.compliant(incomplete)
    assert not m4_measure.compliant(invalid)
    assert json.dumps(invalid, sort_keys=True) == (
        '{"latency_ms": null, "peak_pss_bytes": null, "processes": null}'
    )


def test_m4_compliance_rejects_failed_scores_and_incomplete_process_samples():
    score = {
        "success": True,
        "missing_strings": [],
        "leaked_strings": [],
        "missing_actions": [],
        "extra_actions": [],
        "table_cells": [{"matched": True}],
        "action_states": [{"matched": True}],
    }
    warm = {
        "success": True,
        "score": score,
        "extracted_tokens": 4,
        "serialized_tokens": 12,
    }
    valid = {
        "returncode": 0,
        "latency_ms": 12.0,
        "peak_pss_bytes": 100,
        "processes": 1,
        "sample_count": 1,
        "incomplete_sampling_count": 0,
        "process_samples": [{"complete": True}],
        "cold_event": {"score": score},
        "warm_pages": [warm] * 20,
    }
    assert m4_measure.compliant(valid)
    for changed in (
        {**valid, "returncode": 1},
        {**valid, "process_samples": []},
        {**valid, "incomplete_sampling_count": 1},
        {**valid, "cold_event": {"score": {**score, "leaked_strings": ["hidden"]}}},
        {**valid, "warm_pages": [warm] * 19},
        {**valid, "latency_ms": 300.0},
        {**valid, "peak_pss_bytes": 100 * 2**20},
    ):
        assert not m4_measure.compliant(changed)


def test_m4_matrix_gate_requires_all_registered_cells_to_pass():
    rows = [{"compliant": True}] * 51
    assert m4_measure.matrix_gate(rows)
    assert not m4_measure.matrix_gate(rows[:-1])
    assert not m4_measure.matrix_gate(rows[:-1] + [{"compliant": False}])


def test_m4_spread_rule_uses_overlapping_ranges_and_median_gap():
    assert m4_measure.compare([10, 11, 12], [12, 13, 14]) == "noise"
    assert m4_measure.compare([20, 21, 22], [10, 11, 12]) == "loss"


def test_sampling_failure_is_never_replaced_by_retry(monkeypatch):
    calls = []

    def missing(parent):
        calls.append(parent)
        raise ProcessLookupError("exited")

    monkeypatch.setattr(m4_measure, "_snapshot_members", missing)
    monkeypatch.setattr(m4_measure.psutil, "Process", lambda pid: object())
    assert m4_measure.process_snapshot(123) == {
        "complete": False,
        "reason": "ProcessLookupError",
    }
    assert len(calls) == 1


def test_malformed_pss_invalidates_observation(monkeypatch):
    class Process:
        pid = 123

        def create_time(self):
            return 1.0

        def children(self, recursive):
            return []

    monkeypatch.setattr(m4_measure.psutil, "Process", lambda pid: Process())
    monkeypatch.setattr(m4_measure.Path, "read_text", lambda path: "Pss: 100 bytes")
    assert m4_measure.process_snapshot(123) == {
        "complete": False,
        "reason": "ValueError",
    }


def test_cold_breakdown_includes_spawn_and_parent_receipt():
    event = {
        "module_start_ns": 4_000_000,
        "fetched_ns": 15_000_000,
        "emit_ns": 17_000_000,
        "profile_ms": {"imports_ms": 6, "network_ms": 5},
    }
    profile = m4_measure._breakdown(1_000_000, 2_000_000, 20_000_000, event)
    assert profile["python_spawn_ms"] == 1
    assert profile["interpreter_ms"] == 2
    assert profile["score_and_record_ms"] == 2
    assert profile["json_ipc_read_ms"] == 3
    assert profile["stage_residual_ms"] == 0
    assert sum(profile.values()) == 19
    gap = m4_measure._breakdown(
        1_000_000,
        2_000_000,
        20_000_000,
        {**event, "profile_ms": {"imports_ms": 6, "network_ms": 4}},
    )
    assert gap["stage_residual_ms"] == pytest.approx(1)
    assert m4_measure._breakdown(1, 2, None, {}) == {}


def test_cold_sampling_includes_final_warm_response():
    if sys.platform != "linux" or not LIBRARY.is_file():
        pytest.skip("requires Linux and the QuickJS spike build")
    with m4_measure.fixture_servers() as base:
        row = m4_measure.measure_case("forms-ssr", base)
    assert row["returncode"] == 0, row["stderr"]
    assert row["incomplete_sampling_count"] == 0
    assert row["process_samples"][0]["phase"] == "cold"
    assert row["process_samples"][-1]["phase"] == "final"
    assert len(row["warm_pages"]) == 20
    assert all(p["success"] for p in row["warm_pages"])
    assert row["cold_profile"]["tokenizer_init_ms"] > 0
    assert row["cold_profile"]["network_ms"] > 0
    assert min(row["cold_profile"].values()) >= 0
    assert sum(row["cold_profile"].values()) == pytest.approx(
        row["latency_ms"], abs=1e-6
    )
    assert "cold_profile" not in row["page"]
    assert row["page"] == row["cold_event"]["page"]


@pytest.mark.skipif(sys.platform != "linux", reason="M4 samples Linux smaps_rollup")
def test_failed_read_invalidates_pss_even_when_final_sample_succeeds(monkeypatch):
    # A tiny stand-in exercises the real pipes and acknowledgement without QuickJS.
    launch = m4_measure.subprocess.Popen

    def worker(command, **kwargs):
        script = (
            "import sys, time\n"
            'print(\'{"phase":"cold"}\', flush=True)\n'
            "time.sleep(0.05)\n"
            "print('{}', flush=True)\n"
            "sys.stdin.buffer.read(1)\n"
        )
        return launch([command[0], "-c", script], **kwargs)

    snapshot = m4_measure.process_snapshot
    first = True

    def miss_once(pid):
        nonlocal first
        if first:
            first = False
            return {"complete": False, "reason": "PermissionError"}
        return snapshot(pid)

    monkeypatch.setattr(m4_measure.subprocess, "Popen", worker)
    monkeypatch.setattr(m4_measure, "process_snapshot", miss_once)
    row = m4_measure.measure_case("forms-ssr", "http://127.0.0.1")
    assert row["returncode"] == 0
    assert row["process_samples"][-1]["phase"] == "final"
    assert row["incomplete_sampling_count"] == 1
    assert row["sampling_failures"][0]["reason"] == "PermissionError"
    assert row["peak"]["pss_bytes"] > 0
    assert row["peak_pss_bytes"] is None
    assert not row["compliant"]


def test_ssrf_gate_creates_missing_output_directory(tmp_path, monkeypatch):
    destination = tmp_path / "nested" / "ssrf-gate"
    requests_by_origin = []

    @contextmanager
    def fake_origin():
        requests = []
        requests_by_origin.append(requests)
        yield "http://127.0.0.1:8080", requests

    class FakeRuntime:
        def execute(self, source):
            if source == "redirectResult":
                return "BLOCKED_DESTINATION"
            requests_by_origin[-1].append("/redirect")
            return "null"

        def drain(self):
            return None

    class FakeBrowser:
        def __init__(self, policy):
            self.runtime = FakeRuntime()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def fetch(self, url):
            requests_by_origin[-1].append(urlsplit(url).path)
            if url.endswith("/redirect"):
                raise AeroError("BLOCKED_DESTINATION", "blocked")
            return {"success": True}

    from urllib.parse import urlsplit

    monkeypatch.setattr("experiments.engine_spike.test_network.origin", fake_origin)
    monkeypatch.setattr(m4_measure, "ExperimentalBrowser", FakeBrowser)

    m4_measure.run_ssrf(destination)

    receipt = json.loads((destination / "ssrf.json").read_text())
    assert receipt["passed"] is True


def test_cycle_gate_creates_missing_output_directory(tmp_path, monkeypatch):
    destination = tmp_path / "nested" / "cycles"
    samples = [{"threads": 3, "processes": 1, "fds": 7}] * 201
    process = m4_measure.subprocess.CompletedProcess(
        args=[], returncode=0, stdout=json.dumps({"samples": samples}), stderr=""
    )
    monkeypatch.setattr(m4_measure.subprocess, "run", lambda *args, **kwargs: process)

    m4_measure.run_cycles(destination)

    receipt = json.loads((destination / "cycles.json").read_text())
    assert receipt["gate"]["passed"] is True
