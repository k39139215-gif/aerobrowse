"""Registered tolerances distinguish allocator noise from sustained growth."""

import json
import os
import subprocess
import sys

import pytest

from benchmarks.phase2 import memory_gate as gate


def test_pss_coverage_rejects_partial_or_inconsistent_cycles():
    from benchmarks.phase2.snapshot_observer import assess_pss

    members = [
        {"pid": 1, "pss_bytes": 8, "rss_bytes": 20},
        {"pid": 2, "pss_bytes": 9, "rss_bytes": 13},
    ]
    peak = {
        "complete": True,
        "pss_bytes": 17,
        "rss_bytes": 33,
        "processes": 2,
        "members": members,
    }
    row = {
        "iteration": 1,
        "pid": 1,
        "peak": peak,
        "live_samples": 1,
        "errors": {"NoSuchProcess": 1},
    }
    assert assess_pss([row], 1)["pss_coverage"]
    assert not assess_pss([row], 2)["pss_coverage"]
    for change in (
        {"peak": None},
        {"live_samples": 0},
        {"errors": {"PermissionError": 1}},
        {"peak": {**peak, "pss_bytes": 18}},
        {"peak": {**peak, "members": members[:1]}},
        {"peak": {**peak, "complete": False}},
        {"pid": 3},
    ):
        assert not assess_pss([{**row, **change}], 1)["pss_coverage"]


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="delegated isolated Chromium")
def test_untraced_composed_cycle(tmp_path, capsys):
    import asyncio

    manifest = {"files": {}, "commit": "test", "source_sha256": "test"}
    summary = asyncio.run(
        gate.run("workload", manifest, tmp_path, 0, 1, allocations=False, composed=True)
    )
    assert summary["error"] is None and summary["workload_cycles"] == 1
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [e["phase"] for e in events] == [
        "start",
        "navigate",
        "fill",
        "click",
        "closed",
    ]
    assert all(e["iteration"] == 1 and e["pid"] == os.getpid() for e in events)
    (tmp_path / "run.json").write_text(json.dumps(summary))
    assert not gate.analyze(tmp_path)
    assert (
        "pss_coverage"
        in json.loads((tmp_path / "analysis.json").read_text())["violations"]
    )


def test_tree_memory_includes_live_child_and_marks_complete():
    child = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import os, time; os.write(1, b'ready\\n'); time.sleep(30)",
        ],
        stdout=subprocess.PIPE,
    )
    try:
        assert child.stdout.readline() == b"ready\n"
        parent = gate.psutil.Process()
        result = gate.tree_memory(parent)
        assert result["tree_rss_bytes"] > result["parent_rss_bytes"] > 0
        assert result["processes"] >= 1
        assert result["incomplete_reads"] == 0
    finally:
        child.terminate()
        child.wait(timeout=5)
        child.stdout.close()


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="delegated isolated Chromium")
def test_untraced_browser_cycle_measures_children_and_cleans_up(tmp_path):
    import asyncio

    manifest = {"files": {}, "commit": "test", "source_sha256": "test"}
    result = asyncio.run(
        gate.run("workload", manifest, tmp_path, 0, 1, allocations=False)
    )
    assert result["error"] is None
    data = [
        json.loads(line)
        for line in (tmp_path / "samples.jsonl").read_text().splitlines()
    ]
    busy = [r for r in data if r["kind"] == "busy_tree"]
    assert len(busy) == result["iterations"] == 1
    assert busy[0]["tree_rss_bytes"] > busy[0]["parent_rss_bytes"]
    assert busy[0]["processes"] > 0 and busy[0]["complete_live_samples"] == 3
    assert data[-1]["kind"] == "cleanup"
    assert data[-1]["processes"] == data[-1]["active_sessions"] == 0
    assert not list(tmp_path.glob("*.snapshot"))


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="delegated cgroups")
def test_production_control_does_not_trace_or_capture_gc(tmp_path, monkeypatch):
    import asyncio

    def forbidden(*args):
        pytest.fail("Production monitor enabled allocation diagnostics")

    assert os.environ.get("AEROBROWSE_CGROUP_ROOT")
    monkeypatch.setattr(gate.tracemalloc, "start", forbidden)
    monkeypatch.setattr(gate, "diagnostic", forbidden)
    monkeypatch.setattr(gate.gc, "get_count", forbidden)
    manifest = {"files": {}, "commit": "test", "source_sha256": "test"}
    result = asyncio.run(
        gate.run("control", manifest, tmp_path, 0, 1, allocations=False)
    )
    assert result["error"] is None
    assert result["allocation_tracing"] is False
    data = [
        json.loads(line)
        for line in (tmp_path / "samples.jsonl").read_text().splitlines()
    ]
    assert {row["kind"] for row in data} == {"sample", "cleanup"}
    assert not list(tmp_path.glob("*.snapshot"))
    assert all("gc_counts" not in row and row["active_sessions"] == 0 for row in data)


def test_untraced_assessment_requires_every_busy_cycle_and_no_diagnostics():
    samples = rows()
    samples.extend(
        {"kind": "sample", "scheduled_seconds": tick, "lateness_seconds": 0}
        for tick in range(0, 2101, 10)
    )
    summary = {
        "mode": "workload",
        "warmup_seconds": 300,
        "requested_measured_seconds": 1800,
        "measured_seconds": 1800,
        "allocation_tracing": False,
        "iterations": 2,
        "error": None,
        "source_unchanged": True,
    }
    busy = [
        {
            "kind": "busy_tree",
            "iteration": i,
            "tree_rss_bytes": 300_000_000,
            "parent_rss_bytes": 100_000_000,
            "processes": 10,
            "elapsed_seconds": 400 * i,
            "complete_live_samples": 3,
            "denied_reads_total": 0,
            "incomplete_reads_total": 1,
        }
        for i in (1, 2)
    ]
    assert "busy_tree_coverage" in gate.assess_untraced(summary, samples)["violations"]
    result = gate.assess_untraced(summary, samples + busy)
    assert result["violations"] == []
    assert result["tree_rss_max_bytes"] == 300_000_000
    assert result["tree_racing_reads"] == 2
    samples.append({"kind": "diagnostic"})
    assert (
        "allocation_diagnostics"
        in gate.assess_untraced(summary, samples + busy)["violations"]
    )


def test_short_control_cannot_close_gate_and_final_resource_drift_fails():
    summary = {
        "mode": "control",
        "warmup_seconds": 0,
        "requested_measured_seconds": 300,
        "measured_seconds": 300,
        "allocation_tracing": False,
        "iterations": 1,
        "error": None,
        "source_unchanged": True,
    }
    assert "duration" in gate.assess_untraced(summary, [])["violations"]
    summary.update(
        mode="workload",
        warmup_seconds=300,
        requested_measured_seconds=1800,
        measured_seconds=1801,
    )
    data = rows()
    data.append({**data[-1], "elapsed_seconds": 2101, "fds": 13})
    assert "final_cleanup_fds" in gate.assess_untraced(summary, data)["violations"]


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
