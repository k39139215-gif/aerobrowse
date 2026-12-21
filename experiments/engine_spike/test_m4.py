import json

from experiments.engine_spike import m4_measure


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
