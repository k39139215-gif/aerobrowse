from benchmarks.warm_session_head_to_head import percentile, summarize


def test_percentile_uses_nearest_rank():
    assert percentile([1, 2, 3, 4, 5], 0.95) == 5
    assert percentile([1, 2, 3, 4, 5], 0.50) == 3
    assert percentile([], 0.95) is None


def test_summary_keeps_failures_in_denominator():
    samples = [
        {
            "success": True,
            "warm_request_ms": 10.0,
            "navigation_ms": 7.0,
            "extraction_ms": 3.0,
            "output_tokens": 20,
            "marker_recall": 1.0,
            "active_engine": "turbo",
        },
        {
            "success": False,
            "warm_request_ms": 100.0,
            "navigation_ms": None,
            "extraction_ms": None,
            "output_tokens": 0,
            "marker_recall": 0.0,
            "active_engine": None,
        },
    ]
    result = summarize(samples)
    assert result["successful_runs"] == 1
    assert result["total_runs"] == 2
    assert result["median_warm_request_ms"] == 10.0
    assert result["active_engine_counts"] == {"turbo": 1}
