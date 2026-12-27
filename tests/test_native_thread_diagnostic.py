import importlib.util
import runpy
from pathlib import Path

trace = runpy.run_path(
    Path(__file__).resolve().parents[1]
    / "evidence/native-recovery-2026-12-17/thread-diagnostic/trace.py"
)
read_thread_details = trace["read_thread_details"]
build_source_manifest = trace["build_source_manifest"]
source_files = trace["SOURCE_FILES"]


def test_thread_trace_reads_tids_and_names(tmp_path):
    first = tmp_path / "123" / "task" / "41"
    second = tmp_path / "123" / "task" / "42"
    first.mkdir(parents=True)
    second.mkdir(parents=True)
    (first / "comm").write_text("main-thread\n", encoding="utf-8")
    (second / "comm").write_text("tokio-rt-worker\n", encoding="utf-8")

    details, complete = read_thread_details(123, tmp_path)

    assert details == [
        {"tid": 41, "name": "main-thread"},
        {"tid": 42, "name": "tokio-rt-worker"},
    ]
    assert complete is True


def test_thread_trace_marks_missing_task_directory_incomplete(tmp_path):
    details, complete = read_thread_details(123, tmp_path)

    assert details == []
    assert complete is False


def test_diagnostic_source_manifest_hashes_required_inputs(tmp_path):
    for name in source_files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name, encoding="utf-8")

    manifest = build_source_manifest(tmp_path)

    assert set(manifest["files"]) == set(source_files)
    assert len(manifest["source_sha256"]) == 64
    assert manifest["commit"] == f"diagnostic-source:{tmp_path.name}"


def load_thread_analysis():
    path = Path(__file__).resolve().parents[1] / (
        "evidence/native-recovery-2026-12-17/thread-diagnostic/analyze.py"
    )
    spec = importlib.util.spec_from_file_location("thread_analysis", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def thread_row(elapsed, tids, *, complete=True):
    return {
        "elapsed_seconds": elapsed,
        "threads": len(tids),
        "thread_trace_complete": complete,
        "thread_details": [{"tid": tid, "name": "tokio-rt-worker"} for tid in tids],
    }


def test_thread_analysis_reports_new_worker_after_warmup():
    rows = [thread_row(100, [1]), thread_row(301, [1, 2]), thread_row(840, [1, 2, 3])]

    result = load_thread_analysis().summarize(rows, warmup=300)

    assert result["baseline_threads"] == 2
    assert result["post_warmup_counts"] == [2, 3]
    assert result["post_warmup_changes"] == [
        {
            "elapsed_seconds": 840,
            "before": 2,
            "after": 3,
            "added": [{"tid": 3, "name": "tokio-rt-worker"}],
            "removed": [],
        }
    ]


def test_thread_analysis_reports_turnover_with_unchanged_count():
    rows = [thread_row(301, [1, 2]), thread_row(305, [1, 3])]

    result = load_thread_analysis().summarize(rows, warmup=300)

    assert result["post_warmup_counts"] == [2]
    change = result["post_warmup_changes"][0]
    assert change["added"][0]["tid"] == 3
    assert change["removed"][0]["tid"] == 2


def test_thread_analysis_exposes_incomplete_traces():
    rows = [thread_row(301, [1]), thread_row(305, [1], complete=False)]

    result = load_thread_analysis().summarize(rows, warmup=300)

    assert result["incomplete_samples"] == 1
    assert result["all_traces_complete"] is False


def test_thread_analysis_requires_a_measured_baseline():
    result = load_thread_analysis().summarize([thread_row(20, [1])], warmup=300)

    assert result["baseline_threads"] is None
    assert result["post_warmup_changes"] == []
