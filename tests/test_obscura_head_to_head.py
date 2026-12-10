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
