"""Native soak acceptance rejects duration, cleanup and token failures."""

import pytest

from benchmarks.phase2 import native_memory


def test_native_memory_requires_thirty_minutes_and_every_scheduled_sample():
    cleanups = [
        {
            "kind": "cleanup",
            "iteration": minute + 1,
            "elapsed_seconds": 300 + minute * 60 + 1,
            "parent_rss_bytes": 100_000_000,
            "threads": 8,
            "fds": 6,
            "processes": 0,
            "active_sessions": 0,
        }
        for minute in range(30)
    ]
    samples = [
        {"scheduled_seconds": tick, "lateness_seconds": 0}
        for tick in range(0, 2101, 10)
    ]
    assert native_memory.assess(cleanups, samples)["success"]
    assert not native_memory.assess(cleanups, samples[:-1])["success"]
    assert not native_memory.assess(cleanups[:-1], samples)["success"]
    dirty = [dict(row) for row in cleanups]
    dirty[-1]["processes"] = 1
    assert not native_memory.assess(dirty, samples)["success"]
    dirty[-1]["processes"] = 0
    dirty[-1]["parent_rss_bytes"] = 104_000_000
    assert not native_memory.assess(dirty, samples)["success"]


def test_native_memory_rejects_estimated_or_incorrect_tokens():
    native_memory.verify_snapshot(
        {"success": True, "markdown": "Hello", "extracted_tokens": 1}
    )
    for page in (
        {"success": False},
        {"success": True, "markdown": "Hello"},
        {"success": True, "markdown": "Hello", "extracted_tokens": 2},
    ):
        with pytest.raises(ValueError):
            native_memory.verify_snapshot(page)
