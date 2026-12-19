"""The independent native soak replay applies the registered acceptance rules."""

from benchmarks.phase2.native_memory_replay import assess_observation


def _cleanups(thread_change=None):
    rows = [
        {
            "kind": "cleanup",
            "iteration": 0,
            "elapsed_seconds": 299,
            "parent_rss_bytes": 100_000_000,
            "threads": 2,
            "fds": 4,
            "processes": 0,
            "active_sessions": 0,
        }
    ]
    for minute in range(30):
        rows.append(
            {
                "kind": "cleanup",
                "iteration": minute + 1,
                "elapsed_seconds": 301 + minute * 60,
                "parent_rss_bytes": 100_000_000,
                "threads": 15 + (thread_change is not None and minute >= thread_change),
                "fds": 9,
                "processes": 0,
                "active_sessions": 0,
            }
        )
    return rows


def _schedule():
    return [
        {"scheduled_seconds": tick, "lateness_seconds": 0}
        for tick in range(0, 2101, 10)
    ]


def test_native_replay_accepts_flat_post_warmup_resources():
    result = assess_observation(_cleanups(), _schedule())

    assert result["violations"] == []
    assert result["cleanup_counts"]["threads"] == [15]
    assert result["success"] is True


def test_native_replay_rejects_post_warmup_thread_growth():
    result = assess_observation(_cleanups(thread_change=12), _schedule())

    assert result["violations"] == ["threads"]
    assert result["cleanup_counts"]["threads"] == [15, 16]
    assert result["success"] is False


def test_native_replay_rejects_missing_final_scheduled_sample():
    result = assess_observation(_cleanups(), _schedule()[:-1])

    assert result["violations"] == ["scheduled_samples"]
    assert result["success"] is False
