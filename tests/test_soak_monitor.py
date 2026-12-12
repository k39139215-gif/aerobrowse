"""Growth detection rejects trends and ignores bounded warmup/oscillation."""

from benchmarks.phase2 import soak


def test_monitor_retains_bounded_history_and_complete_summary():
    history = soak.SoakHistory()
    for index in range(10_000):
        history.record(
            {
                "elapsed_seconds": index,
                "parent_rss_bytes": 100,
                "threads": 2,
                "processes": 0,
                "fds": 8,
            }
        )
    assert history.iterations == 10_000
    assert len(history.window) == 6
    assert history.first_rss == history.last_rss == history.max_rss == 100
    assert history.violations() == []


def test_sustained_rss_growth_fails_after_minute_windows():
    history = soak.SoakHistory()
    for second in range(0, 601, 10):
        history.record(
            {
                "elapsed_seconds": second,
                "parent_rss_bytes": 100 + second,
                "threads": 2,
                "processes": 0,
                "fds": 8,
            }
        )
    assert history.violations() == ["parent_rss_bytes"]


def test_rss_collection_sawtooth_does_not_count_as_sustained_growth():
    history = soak.SoakHistory()
    for second in range(0, 601, 10):
        history.record(
            {
                "elapsed_seconds": second,
                "parent_rss_bytes": 100 + second % 60,
                "threads": 2,
                "processes": 0,
                "fds": 8,
            }
        )
    assert history.violations() == []


def test_short_rss_warmup_does_not_claim_sustained_growth():
    history = soak.SoakHistory()
    for second in range(0, 120, 10):
        history.record(
            {
                "elapsed_seconds": second,
                "parent_rss_bytes": 100 + second,
                "threads": 2,
                "processes": 0,
                "fds": 8,
            }
        )
    assert history.violations() == []


def test_monotonic_resource_growth_is_a_failure():
    rows = [
        {"parent_rss_bytes": 100 + i, "threads": 2, "processes": 0, "fds": 8}
        for i in range(8)
    ]
    assert soak.growth_violations(rows) == ["parent_rss_bytes"]


def test_flat_and_oscillating_counts_are_not_monotonic_growth():
    rows = [
        {"parent_rss_bytes": 100 + i % 2, "threads": 2, "processes": 0, "fds": 8}
        for i in range(8)
    ]
    assert soak.growth_violations(rows) == []
