from benchmarks.obscura_head_to_head import marker_metrics


def test_marker_metrics_are_case_insensitive_and_report_losses():
    result = marker_metrics(
        "API Reference and nested child",
        ("api reference", "Nested child", "Missing"),
    )
    assert result["retained_markers"] == ["api reference", "Nested child"]
    assert result["marker_recall"] == 0.6667


def test_marker_metrics_handles_empty_ground_truth():
    result = marker_metrics("anything", ())
    assert result["retained_markers"] == []
    assert result["marker_recall"] is None



def test_javascript_fixture_marker_requires_script_execution():
    from benchmarks.obscura_head_to_head import EXPECTED, FIXTURES

    assert "Hydrated content marker" not in FIXTURES["javascript_app"]
    assert EXPECTED["javascript_app"] == ("Hydrated content marker",)


def test_run_process_takes_an_immediate_memory_sample():
    import sys

    from benchmarks.obscura_head_to_head import run_process

    result = run_process(
        [sys.executable, "-c", "import time; time.sleep(0.1)"], timeout=2
    )
    assert result["return_code"] == 0
    assert result["rss_sample_count"] >= 1
