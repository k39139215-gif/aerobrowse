"""Registered tolerances distinguish allocator noise from sustained growth."""

import json

import pytest

from benchmarks.phase2 import memory_gate as gate


def rows(values=None):
    values = values or [100_000_000] * 30
    return [
        {
            "kind": "cleanup",
            "elapsed_seconds": 300 + minute * 60 + second,
            "parent_rss_bytes": rss,
            "threads": 3,
            "processes": 0,
            "fds": 12,
            "active_sessions": 0,
        }
        for minute, rss in enumerate(values)
        for second in (1, 11, 21, 31, 41, 51)
    ]


def test_flat_and_small_plateau_pass_with_exact_growth_reported():
    result = gate.assess(rows([100_000_000] + [100_150_000] * 29))
    assert result["violations"] == []
    assert result["max_growth_percent"] == pytest.approx(0.15)


@pytest.mark.parametrize("excess,failed", [(2_000_000, False), (2_000_001, True)])
def test_rss_magnitude_boundary(excess, failed):
    result = gate.assess(rows([100_000_000] + [100_000_000 + excess] * 29))
    assert ("rss_magnitude" in result["violations"]) is failed


def test_trend_fails_even_below_magnitude_cap():
    result = gate.assess(rows([100_000_000 + i * 50_000 for i in range(30)]))
    assert result["violations"] == ["rss_trend"]
    assert result["slope_bytes_per_minute"] == 50_000
    assert result["concordance"] == 1


def test_oscillation_is_not_a_positive_trend():
    assert (
        gate.assess(rows([100_000_000 + i % 2 * 100_000 for i in range(30)]))[
            "violations"
        ]
        == []
    )


@pytest.mark.parametrize("metric", ["threads", "fds", "processes", "active_sessions"])
def test_single_resource_drift_fails(metric):
    samples = rows()
    samples[45][metric] += 1
    assert metric in gate.assess(samples)["violations"]


def test_missing_minute_and_shortened_runs_cannot_pass():
    assert "missing_minutes" in gate.assess(rows()[:-6])["violations"]
    assert "shortened" in gate.assess(rows(), measured_seconds=1799)["violations"]


def test_periodic_active_load_counts_do_not_change_cleanup_baseline():
    samples = rows()
    samples.append({**samples[0], "kind": "sample", "threads": 50, "processes": 12})
    assert gate.assess(samples)["violations"] == []


def test_sample_coverage_rejects_missing_or_duplicate_intervals():
    samples = [
        {"scheduled_seconds": tick, "lateness_seconds": 0}
        for tick in range(0, 2101, 10)
    ]
    assert gate.covered(samples, 10)
    assert not gate.covered(samples[1:], 10)
    assert not gate.covered(samples[:-1] + [samples[0]], 10)
    samples[0]["lateness_seconds"] = 31
    assert not gate.covered(samples, 10)


def test_freeze_detects_modified_source_and_output_stays_external(tmp_path):
    source = tmp_path / "repo"
    source.mkdir()
    (source / "example.py").write_text("original")
    manifest = {"files": {"example.py": gate.sha256(source / "example.py")}}
    gate.verify_freeze(source, manifest)
    (source / "example.py").write_text("changed")
    with pytest.raises(RuntimeError, match="Frozen file changed"):
        gate.verify_freeze(source, manifest)
    with pytest.raises(ValueError, match="outside"):
        gate.output_directory(source, source / "run")


def test_diagnostics_are_dumped_with_gc_stats_without_forced_collection(
    tmp_path, monkeypatch
):
    def forbidden(*args):
        pytest.fail("forced collection changes the observation")

    monkeypatch.setattr(gate.gc, "collect", forbidden)
    gate.tracemalloc.start(1)
    try:
        with (tmp_path / "raw.jsonl").open("w") as stream:
            gate.diagnostic(stream, tmp_path, 0, 0)
        row = json.loads((tmp_path / "raw.jsonl").read_text())
        assert row["kind"] == "diagnostic" and row["gc_stats"]
        assert gate.tracemalloc.Snapshot.load(str(tmp_path / row["snapshot"]))
    finally:
        gate.tracemalloc.stop()
