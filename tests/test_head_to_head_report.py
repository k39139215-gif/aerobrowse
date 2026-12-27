from benchmarks.head_to_head.report import frequencies, outcomes, quality


def test_quality_keeps_mixed_results_and_actual_counts():
    example = {
        "found_strings": 1,
        "expected_strings": 2,
        "prohibited_strings": 1,
        "leaked_strings": ["a"],
        "table_cells": [],
        "expected_actions": 1,
        "correct_actions": 1,
        "actual_actions": 2,
    }
    assert quality(example) == (1, 0, 1, None, 2)
    assert (
        frequencies(
            [quality(example)[1], quality({**example, "leaked_strings": []})[1]], 1
        )
        == "0/1 ×1, 1/1 ×1"
    )
    assert outcomes([1, 2, 3, None], [2, 2, 2, 1]) == "1/1/1/1"
    assert outcomes([None], [None]) == "–"
