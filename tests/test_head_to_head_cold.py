"""Exercise the actual worker and pipes with cold-only and legacy request counts."""

import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

from benchmarks.head_to_head import runner


@pytest.mark.skipif(
    sys.platform != "linux" or getattr(os, "geteuid", lambda: -1)() != 1000,
    reason="Linux workload account for real benchmark subprocesses",
)
@pytest.mark.parametrize("engine", ["S", "P", "T"])
@pytest.mark.parametrize("cold_only, expected", [(True, 1), (False, 21)])
def test_real_worker_request_count_and_cleanup(
    monkeypatch, cold_only, expected, engine
):
    if engine == "T":
        pytest.importorskip("aerobrowse._native")
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            body = b"<main><h1>Harness response</h1><p>Owned benchmark document.</p></main>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    real_popen = subprocess.Popen

    def unprivileged_launcher(command, **kwargs):
        # This unit test runs inside the delegated workload already. Replace only
        # its root-owned outer wrapper, retaining the real barrier and worker.
        assert command[:3] == ["bash", "scripts/run-portable-linux.sh", "--"]
        return real_popen(
            [
                "bash",
                "-c",
                '"$@"; status=$?; wait; exit "$status"',
                "test-wrapper",
                *command[3:],
            ],
            **kwargs,
        )

    monkeypatch.setattr(runner.subprocess, "Popen", unprivileged_launcher)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    case = {
        "id": "cold-control",
        "must_appear": ["Harness response"],
        "must_not_appear": ["Prohibited value"],
        "actions": [],
        "table_cells": [],
    }
    try:
        options = {"cold_only": True} if cold_only else {}
        row = runner.run_cell(
            case,
            f"http://127.0.0.1:{httpd.server_port}",
            engine,
            Path("/unused"),
            1,
            **options,
        )
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()
    assert seen == ["/cold-control"] * expected, row
    assert len(row["requests"]) == expected
    assert all(r["raw"]["success"] for r in row["requests"])
    assert all(r["metrics"]["found_strings"] == 1 for r in row["requests"])
    assert row["cold_ms"] > 0
    assert (row["warm_ms"] is None) is cold_only
    assert row["exit"] == 0
    assert row["survivors"] == [] and not row["wrapper_cgroup_left"]
    assert row["memory"]["valid"]
