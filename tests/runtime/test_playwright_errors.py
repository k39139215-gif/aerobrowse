"""The worker should return a safe error and keep processing requests."""

import json
import subprocess
import sys


def test_uncaught_playwright_error_is_correlated_redacted_and_recoverable():
    # Inject a library error at the engine boundary, leaving the actual framed
    # stdin/stdout loop, view retention and the second operation in place.
    script = """
from playwright.sync_api import Error
from aerobrowse.engine import AeroBrowser
from aerobrowse.errors import AeroError
from aerobrowse.runtime import _worker_main

def fail(self):
    raise Error('private-page-detail')

AeroBrowser.snapshot = fail
try:
    _worker_main()
except AeroError as error:
    if error.code != 'WORKER_PROTOCOL_ERROR':
        raise
"""
    frames = [
        {"quotas": False},
        {"id": "one", "operation": "snapshot", "args": [], "kwargs": {}},
        {"id": "two", "operation": "capabilities", "args": [], "kwargs": {}},
    ]
    run = subprocess.run(
        [sys.executable, "-c", script],
        input="".join(json.dumps(frame) + "\n" for frame in frames),
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert run.returncode == 0
    ready, first, second = map(json.loads, run.stdout.splitlines())
    assert ready["state"] == "READY"
    assert first["id"] == "one" and first["result"]["success"] is False
    assert first["result"]["error"]["code"] == "BROWSER_OPERATION_FAILED"
    assert second["id"] == "two" and second["result"]["success"]
    assert "private-page-detail" not in run.stdout + run.stderr
    assert "Traceback" not in run.stderr
