"""Two-engine fixture receipts; privileged observer reads PSS without relaxing Chromium."""

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any

import psutil
from playwright.sync_api import Error as PlaywrightError

from benchmarks.compatibility.fixtures import ROOT, TRUTH, cases, fixture_servers
from benchmarks.compatibility.metrics import process_tree_memory, score
from benchmarks.provenance import source_metadata


def emit(value):
    print(json.dumps(value), flush=True)


def worker(case, base):
    from aerobrowse.engine import AeroBrowser
    from aerobrowse.security import NetworkPolicy

    emit({"pid": os.getpid(), "stage": "idle"})
    time.sleep(0.3)
    url = base + ("/" + case["id"] if "feature" in case else "/")
    results = {}
    for mode in ("turbo", "fidelity"):
        emit({"stage": mode})
        with AeroBrowser(
            default_mode=mode, policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
        ) as browser:
            snapshot = browser.fetch(url)
            readiness_error = None
            if mode == "fidelity" and snapshot.get("success"):
                try:
                    assert browser._fidelity is not None
                    page = browser._fidelity.current_page
                    page.wait_for_selector(
                        case["ready"], state="attached", timeout=10000
                    )
                    if case.get("framework") == "nextjs":
                        page.wait_for_selector(
                            "main[data-hydrated='true']",
                            state="attached",
                            timeout=10000,
                        )
                    snapshot = browser.snapshot()
                except PlaywrightError as exc:
                    readiness_error = type(exc).__name__
                emit({"stage": "rendered"})
                time.sleep(0.25)
            results[mode] = {
                "snapshot": snapshot,
                "readiness_error": readiness_error,
                "metrics": score(case, snapshot, base),
            }
            if mode == "turbo":
                results[mode]["escalation_correct"] = (
                    snapshot.get("needs_fidelity") is case["needs_fidelity"]
                )
            if (
                mode == "fidelity"
                and snapshot.get("success")
                and case.get("transition")
            ):
                change = case["transition"]
                target = next(
                    (a for a in snapshot["actions"] if a["label"] == change["label"]),
                    None,
                )
                if target:
                    emit({"stage": "route"})
                    following = browser.click(target["id"], snapshot["generation"])
                    results[mode]["transition"] = {
                        "snapshot": following,
                        "matched": following.get("success")
                        and all(
                            t in following.get("markdown", "")
                            for t in change["must_appear"]
                        )
                        and following["url"].endswith(change["url_path"]),
                    }
        emit({"stage": "closed"})
        results[mode]["cleanup_descendants"] = len(
            psutil.Process().children(recursive=True)
        )
    time.sleep(0.25)
    emit({"results": results})


def observed(case, base):
    runtime = Path(sys.executable)
    command = [
        "bash",
        str(ROOT / "scripts/run-portable-linux.sh"),
        "--",
        str(runtime),
        "-m",
        "benchmarks.compatibility.run",
        "worker",
        case["id"],
        base,
    ]
    started = time.monotonic()
    stage, pid, peak, idle = "starting", None, None, None
    samples = incomplete = 0
    errors: Counter[str] = Counter()
    stage_peaks: dict[str, Any] = {}
    stop = threading.Event()
    lock = threading.Lock()

    def observe():
        nonlocal samples, incomplete, peak, idle
        with lock:
            if pid is not None:
                try:
                    row = process_tree_memory(pid)
                    row.update(stage=stage, elapsed_seconds=time.monotonic() - started)
                    samples += 1
                    if not row["complete"]:
                        incomplete += 1
                        for error in row["errors"]:
                            errors[error["error"]] += 1
                    elif stage == "idle":
                        idle = row
                    elif (
                        stage in {"fidelity", "rendered", "route"}
                        and row["processes"] > 1
                    ):
                        if (
                            stage not in stage_peaks
                            or row["pss_bytes"] > stage_peaks[stage]["pss_bytes"]
                        ):
                            stage_peaks[stage] = row
                        if peak is None or row["pss_bytes"] > peak["pss_bytes"]:
                            peak = row
                except (OSError, psutil.Error) as exc:
                    incomplete += 1
                    errors[type(exc).__name__] += 1

    def sample():
        while not stop.is_set():
            observe()
            stop.wait(0.1)

    with subprocess.Popen(
        command,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    ) as process:
        assert process.stdout is not None and process.stderr is not None
        stdout, stderr_stream = process.stdout, process.stderr
        monitor = threading.Thread(target=sample, daemon=True)
        monitor.start()
        result = None
        # Drain stderr concurrently; retain a bounded tail for fixture failures.
        stderr = []

        def drain():
            for line in stderr_stream:
                stderr.append(line[-2000:])
                if len(stderr) > 20:
                    del stderr[0]

        drain_thread = threading.Thread(target=drain, daemon=True)
        drain_thread.start()

        def terminate():
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)

        timer = threading.Timer(120, terminate)
        timer.start()
        try:
            for line in stdout:
                value = json.loads(line)
                pid = value.get("pid", pid)
                stage = value.get("stage", stage)
                if "stage" in value:
                    observe()
                if "results" in value:
                    result = value["results"]
            process.wait(timeout=10)
        finally:
            timer.cancel()
            stop.set()
            monitor.join(timeout=5)
            drain_thread.join(timeout=5)
        return {
            "id": case["id"],
            "rendering": case["rendering"],
            "base_url": base,
            "exit_code": process.returncode,
            "stderr_tail": "".join(stderr),
            "engines": result,
            "memory": {
                "metric": "summed smaps_rollup Pss bytes",
                "interval_seconds": 0.1,
                "samples": samples,
                "incomplete_samples": incomplete,
                "errors": dict(errors),
                "idle_parent": idle,
                "busiest_complete_sample": peak,
                "stage_peaks": stage_peaks,
                "coverage_valid": peak is not None
                and not any(
                    errors.get(name)
                    for name in ("PermissionError", "AccessDenied", "ValueError")
                ),
            },
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("worker", "run"))
    parser.add_argument("argument")
    parser.add_argument("base", nargs="?")
    args = parser.parse_args()
    if args.command == "worker":
        worker(next(c for c in cases() if c["id"] == args.argument), args.base)
        return
    output = Path(args.argument)
    output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(ROOT / "tests/compatibility"))
    from test_frameworks import server

    metadata = {
        **source_metadata(ROOT),
        "ground_truth_sha256": hashlib.sha256(TRUTH.read_bytes()).hexdigest(),
        "case_count": len(cases()),
    }
    (output / "source.json").write_text(json.dumps(metadata, indent=2))
    with fixture_servers() as base, (output / "results.jsonl").open("x") as stream:
        for case in cases():
            if "framework" in case:
                with server(case["framework"]) as framework_base:
                    row = observed(case, framework_base)
            else:
                row = observed(case, base)
            stream.write(json.dumps(row) + "\n")
            stream.flush()
            emit(
                {
                    "fixture": case["id"],
                    "exit": row["exit_code"],
                    "pss_complete": row["memory"]["coverage_valid"],
                }
            )


if __name__ == "__main__":
    main()
