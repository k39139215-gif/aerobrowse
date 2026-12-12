"""Windows kernel cleanup and fail-closed browser capability checks."""

import subprocess
import sys

import psutil
import pytest

from aerobrowse.errors import AeroError
from aerobrowse.runtime import ResourceLimits, ResourcePool

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows platform")


@pytest.mark.parametrize("close_pool", [False, True])
def test_job_close_terminates_worker_and_descendants(close_pool):
    pool = ResourcePool(ResourceLimits(processes=4))
    group = pool.session()
    process = subprocess.Popen(
        [
            getattr(sys, "_base_executable", sys.executable),
            "-u",
            "-c",
            (
                "import subprocess,sys,time;sys.stdin.readline();"
                "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);"
                "print(child.pid,flush=True);time.sleep(60)"
            ),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    child = None
    try:
        pool.group.attach(process)
        group.attach(process)
        process.stdin.write("go\n")
        process.stdin.flush()
        child = psutil.Process(int(process.stdout.readline().strip()))
        assert child.is_running()
        if close_pool:
            pool.close()
        else:
            group.close()
        process.wait(timeout=5)
        _, alive = psutil.wait_procs([child], timeout=5)
        assert not alive, "Windows job close left a descendant running"
    finally:
        group.close()
        pool.close()
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        if child and child.is_running():
            child.kill()
            child.wait(timeout=5)


def test_windows_fidelity_rejects_before_starting_playwright(monkeypatch):
    from aerobrowse import fidelity

    def unexpected_launch():
        pytest.fail("Unsupported Windows Fidelity attempted a browser launch")

    monkeypatch.setattr(fidelity, "sync_playwright", unexpected_launch)
    engine = fidelity.FidelityEngine()
    try:
        with pytest.raises(AeroError) as error:
            engine._ensure_page()
        assert error.value.code == "NETWORK_ISOLATION_UNAVAILABLE"
        assert engine.browser is None
    finally:
        engine.close()
