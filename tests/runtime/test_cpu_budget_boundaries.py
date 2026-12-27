"""Kernel CPU accounting must also run at worker request boundaries."""

import asyncio
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psutil
import pytest

from aerobrowse.errors import AeroError
from aerobrowse.runtime import ProcessWorker, ResourceLimits, ResourcePool
from aerobrowse.sessions import SessionManager

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(sys.platform != "linux", reason="real cgroup CPU accounting"),
]


@pytest.fixture
def delayed_watchdog(monkeypatch):
    # Hold only background scheduling. Real workers, cgroups and accounting stay
    # active, so an exhausted budget must be observed by the synchronous caller.
    def wait_until_shutdown(worker):
        worker._quota_stop.wait()

    monkeypatch.setattr(ProcessWorker, "_watch_cpu", wait_until_shutdown)


def test_startup_rejects_exhausted_cpu_before_next_watchdog_sample(delayed_watchdog):
    pool = ResourcePool(ResourceLimits(cpu_seconds=0.001))
    worker = ProcessWorker(pool)
    try:
        with pytest.raises(AeroError) as caught:
            worker.start()
        assert caught.value.code == "WORKER_RESOURCE_LIMIT"
        assert worker.process.poll() is not None
    finally:
        worker.terminate()
        pool.close()


def test_request_boundary_fails_closed_when_cpu_accounting_is_unavailable(
    delayed_watchdog, monkeypatch
):
    async def run():
        manager = SessionManager()
        sid = await manager.create("owner")
        worker = manager._sessions[sid].worker
        try:
            await asyncio.to_thread(worker.start)
            pid = worker.pid

            def unavailable():
                raise OSError("injected accounting loss before dispatch")

            monkeypatch.setattr(worker.group, "cpu_seconds", unavailable)
            result = await manager.call("owner", sid, "snapshot")
            assert result["error"]["code"] == "WORKER_RESOURCE_ACCOUNTING_FAILED"
            assert manager.active_sessions == 0 and not psutil.pid_exists(pid)
        finally:
            await manager.close_all()

    asyncio.run(run())


def test_response_rejects_cpu_consumed_during_network_wait(delayed_watchdog):
    entered, release = threading.Event(), threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            entered.set()
            release.wait(20)
            body = b"<main><h1>Completed after CPU exhaustion</h1></main>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    async def run():
        manager = SessionManager(
            allow_networks=("127.0.0.1/32",),
            resource_limits=ResourceLimits(cpu_seconds=2),
        )
        sid = await manager.create("owner")
        worker = manager._sessions[sid].worker
        child = None
        try:
            await asyncio.to_thread(worker.start)
            pid = worker.pid
            child = await asyncio.to_thread(
                subprocess.Popen,
                [
                    sys.executable,
                    "-c",
                    (
                        "import sys,time;sys.stdin.readline();start=time.process_time();\n"
                        "while time.process_time()-start < 2.1: pass"
                    ),
                ],
                stdin=subprocess.PIPE,
            )
            worker.group.attach(child.pid)
            pending = asyncio.create_task(
                manager.call(
                    "owner", sid, "navigate", f"http://127.0.0.1:{server.server_port}/"
                )
            )
            assert await asyncio.to_thread(entered.wait, 10)
            child.stdin.write(b"go\n")
            child.stdin.flush()
            await asyncio.to_thread(child.wait, timeout=15)
            assert child.returncode == 0
            assert worker.group.cpu_seconds() > 2
            release.set()
            result = await pending
            assert result["error"]["code"] == "WORKER_RESOURCE_LIMIT", result
            assert manager.active_sessions == 0 and not psutil.pid_exists(pid)
        finally:
            release.set()
            if child is not None:
                if child.poll() is None:
                    child.kill()
                    await asyncio.to_thread(child.wait, timeout=5)
                child.stdin.close()
            await manager.close_all()

    try:
        asyncio.run(run())
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join()
