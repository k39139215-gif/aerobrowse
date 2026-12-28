"""Owned real processes: in-flight death, hard kill and repeat lifecycle counts."""

import asyncio
import gc
import json
import os
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil
import pytest

from aerobrowse.runtime import ResourceLimits
from aerobrowse.sessions import SessionManager


@pytest.mark.browser
@pytest.mark.skipif(
    sys.platform not in {"linux", "win32"}, reason="kernel CPU accounting"
)
@pytest.mark.parametrize("in_flight", [False, True])
def test_cumulative_cpu_budget_kills_busy_descendants_and_returns_resource_error(
    in_flight,
):
    if in_flight and sys.platform == "win32":
        pytest.skip("SIGSTOP in-flight injection is Linux-only")

    async def run():
        manager = SessionManager(
            max_sessions=1,
            allow_networks=("127.0.0.1/32",),
            resource_limits=ResourceLimits(cpu_seconds=2, cpu_percent=100),
        )
        sid = await manager.create("owner")
        child = None
        try:
            assert (await manager.call("owner", sid, "snapshot"))["error"][
                "code"
            ] == "NO_ACTIVE_PAGE"
            worker = manager._sessions[sid].worker
            pid = worker.pid
            child = await asyncio.to_thread(
                subprocess.Popen,
                [
                    getattr(sys, "_base_executable", sys.executable),
                    "-c",
                    "import sys;sys.stdin.readline();\nwhile True: pass",
                ],
                stdin=subprocess.PIPE,
            )
            worker.group.attach(child if sys.platform == "win32" else child.pid)
            child.stdin.write(b"go\n")
            child.stdin.flush()
            if in_flight:
                os.kill(pid, signal.SIGSTOP)
                pending = asyncio.create_task(manager.call("owner", sid, "snapshot"))
            # CPU seconds are not wall seconds: nested host jobs can further throttle Windows.
            await asyncio.to_thread(child.wait, timeout=30)
            assert child.returncode != 0
            result = (
                await pending
                if in_flight
                else await manager.call("owner", sid, "snapshot")
            )
            assert result["error"]["code"] == "WORKER_RESOURCE_LIMIT", result
            assert manager.active_sessions == 0 and not psutil.pid_exists(pid)
            replacement = await manager.create("owner")
            assert (await manager.call("owner", replacement, "snapshot"))["error"][
                "code"
            ] == "NO_ACTIVE_PAGE"
        finally:
            if child is not None:
                if child.poll() is None:
                    child.kill()
                    await asyncio.to_thread(child.wait, timeout=5)
                child.stdin.close()
            await manager.close_all()

    asyncio.run(run())


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="cgroup CPU accounting")
def test_cpu_accounting_failure_kills_worker_and_fails_closed(monkeypatch):
    async def run():
        manager = SessionManager(max_sessions=1)
        sid = await manager.create("owner")
        try:
            await manager.call("owner", sid, "snapshot")
            worker = manager._sessions[sid].worker

            def unavailable():
                raise OSError("injected accounting loss")

            monkeypatch.setattr(worker.group, "cpu_seconds", unavailable)
            await asyncio.to_thread(worker.process.wait, timeout=5)
            result = await manager.call("owner", sid, "snapshot")
            assert result["error"]["code"] == "WORKER_RESOURCE_ACCOUNTING_FAILED"
            assert manager.active_sessions == 0
        finally:
            await manager.close_all()

    asyncio.run(run())


@pytest.mark.parametrize("budget", [0, -1, float("nan"), float("inf"), 86401])
def test_invalid_cpu_time_budget_is_rejected(budget):
    with pytest.raises(ValueError, match="CPU time"):
        ResourceLimits(cpu_seconds=budget)


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux CPU budget during startup")
def test_cpu_exhaustion_during_startup_returns_resource_limit():
    async def run():
        manager = SessionManager(resource_limits=ResourceLimits(cpu_seconds=0.001))
        sid = await manager.create("owner")
        try:
            result = await manager.call("owner", sid, "snapshot")
            assert result["error"]["code"] == "WORKER_RESOURCE_LIMIT", result
            assert manager.active_sessions == 0
        finally:
            await manager.close_all()

    asyncio.run(run())


@pytest.mark.skipif(sys.platform != "linux", reason="SIGSTOP/SIGKILL contract")
def test_stopped_worker_is_hard_killed_and_slot_released_once():
    async def run():
        manager = SessionManager(max_sessions=1, request_timeout=5)
        sid = await manager.create("owner")
        await manager.call("owner", sid, "snapshot")
        worker = manager._sessions[sid].worker
        pid, directory = worker.pid, worker.directory.name
        try:
            os.kill(pid, signal.SIGSTOP)
            manager.request_timeout = 0.15
            started = time.monotonic()
            result = await manager.call("owner", sid, "snapshot")
            assert result["error"]["code"] == "TIMEOUT"
            assert time.monotonic() - started < 8
            assert not psutil.pid_exists(pid)
            assert not Path(directory).exists()
            assert manager.active_sessions == 0
            assert (await manager.close("owner", sid))["error"][
                "code"
            ] == "SESSION_NOT_FOUND"
            assert manager.active_sessions == 0
            manager.request_timeout = 5
            replacement = await manager.create("owner")
            assert (await manager.call("owner", replacement, "snapshot"))["error"][
                "code"
            ] == "NO_ACTIVE_PAGE"
        finally:
            await manager.close_all()

    asyncio.run(run())


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="isolated Linux Chromium")
def test_chromium_death_during_pending_action_reaps_namespace_and_recovers():
    entered, release = threading.Event(), threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/stall":
                entered.set()
                release.wait(10)
                body = b"released"
            else:
                body = b"""<button onclick="var x=new XMLHttpRequest();x.open('GET','/stall',false);x.send()">Wait</button>"""
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except BrokenPipeError:
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    async def run():
        manager = SessionManager(
            max_sessions=1,
            allow_networks=("127.0.0.1/32",),
            resource_limits=ResourceLimits(processes=256),
        )
        sid = await manager.create("owner")
        try:
            page = await manager.call(
                "owner",
                sid,
                "navigate",
                f"http://127.0.0.1:{server.server_port}/",
                force_fidelity=True,
            )
            assert page["success"], page
            worker = manager._sessions[sid].worker
            directory, group = Path(worker.directory.name), worker.group.path
            tree = psutil.Process(worker.pid).children(recursive=True)
            browser = next(
                p
                for p in tree
                if p.name() in {"chrome", "chromium"}
                and not any(a.startswith("--type=") for a in p.cmdline())
            )
            manager.request_timeout = 3
            action = asyncio.create_task(
                manager.call(
                    "owner", sid, "click", page["actions"][0]["id"], page["generation"]
                )
            )
            assert await asyncio.to_thread(entered.wait, 5), (
                "action did not reach owned blocking endpoint"
            )
            browser.kill()
            result = await action
            assert not result["success"]
            assert result["error"]["code"] in {
                "TIMEOUT",
                "WORKER_CRASHED",
                "ACTION_FAILED",
                "SNAPSHOT_FAILED",
                "NO_ACTIVE_PAGE",
                "PAGE_NAVIGATED",
            }
            following = await manager.call("owner", sid, "snapshot")
            assert not following["success"], following
            if sid in manager._sessions:
                assert (await manager.close("owner", sid))["success"]
            release.set()
            deadline = time.monotonic() + 5
            while any(p.is_running() for p in tree) and time.monotonic() < deadline:
                await asyncio.sleep(0.05)
            assert not any(p.is_running() for p in tree), [
                (p.pid, p.status()) for p in tree if p.is_running()
            ]
            assert not directory.exists() and not group.exists()
            manager.request_timeout = 45
            replacement = await manager.create("owner")
            fresh = await manager.call(
                "owner",
                replacement,
                "navigate",
                f"http://127.0.0.1:{server.server_port}/",
                force_fidelity=True,
            )
            assert fresh["success"] and fresh["generation"] != page["generation"]
        finally:
            release.set()
            await manager.close_all()

    try:
        asyncio.run(run())
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join()


def test_two_hundred_worker_cycles_keep_resource_counts_flat(tmp_path):
    async def run():
        parent = psutil.Process()
        if sys.platform == "win32":
            # Calls are serial. A new to_thread submission can otherwise race
            # the prior executor thread returning to the idle pool.
            asyncio.get_running_loop().set_default_executor(
                ThreadPoolExecutor(max_workers=1)
            )
            idle_threads = threading.active_count() + 1
        manager = SessionManager(max_sessions=1)
        rows = []
        try:
            for index in range(203):
                sid = await manager.create("owner")
                result = await manager.call("owner", sid, "snapshot")
                assert result["error"]["code"] == "NO_ACTIVE_PAGE"
                pid = manager._sessions[sid].worker.pid
                assert (await manager.close("owner", sid))["success"]
                assert not psutil.pid_exists(pid) and manager.active_sessions == 0
                if sys.platform == "win32" and index >= 2:
                    if index == 2:
                        # Release cycles left by earlier tests before the baseline.
                        gc.collect()
                    # Native helpers can release their handles after thread exit.
                    # Require two stable readings without assuming a handle count.
                    async with asyncio.timeout(420 if index == 2 else 150):
                        while True:
                            while parent.num_threads() != idle_threads:
                                await asyncio.sleep(0.25)
                            handles = parent.num_handles()
                            await asyncio.sleep(0.1)
                            if (
                                parent.num_threads() == idle_threads
                                and parent.num_handles() == handles
                            ):
                                break
                        assert threading.active_count() == idle_threads
                if index >= 3:
                    rows.append(
                        {
                            "iteration": index - 2,
                            "threads": parent.num_threads(),
                            "processes": len(parent.children(recursive=True)),
                            "fds": parent.num_fds()
                            if hasattr(parent, "num_fds")
                            else parent.num_handles(),
                        }
                    )
            for metric in ("threads", "processes", "fds"):
                assert len({r[metric] for r in rows}) == 1, (metric, rows)
            assert rows[0]["processes"] == 0
        finally:
            await manager.close_all()
            (tmp_path / "leak-200.json").write_text(
                json.dumps(rows, indent=2), encoding="utf-8"
            )

    asyncio.run(run())


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="real cgroup exhaustion")
@pytest.mark.parametrize(
    "kill_worker", [False, True], ids=["child-oom", "whole-group-oom"]
)
def test_session_oom_returns_resource_code_and_releases_capacity(kill_worker):
    async def run():
        manager = SessionManager(
            max_sessions=1,
            resource_limits=ResourceLimits(memory_bytes=256 * 1024 * 1024),
        )
        sid = await manager.create("owner")
        await manager.call("owner", sid, "snapshot")
        worker = manager._sessions[sid].worker
        if kill_worker:
            (worker.group.path / "memory.oom.group").write_text("1")
        child = await asyncio.to_thread(
            subprocess.Popen,
            [
                sys.executable,
                "-c",
                "import sys;sys.stdin.readline();x=bytearray(512*1024*1024)",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            worker.group.attach(child.pid)
            await asyncio.to_thread(child.communicate, b"go\n", timeout=10)
            assert child.returncode != 0
            assert worker.group.resource_events()["oom_kill"] > 0
            if kill_worker:
                await asyncio.to_thread(worker.process.wait, timeout=5)
            result = await manager.call("owner", sid, "snapshot")
            assert result["error"]["code"] == "WORKER_RESOURCE_LIMIT", result
            assert manager.active_sessions == 0
            replacement = await manager.create("owner")
            recovered = await manager.call("owner", replacement, "snapshot")
            assert recovered["error"]["code"] == "NO_ACTIVE_PAGE", recovered
        finally:
            if child.poll() is None:
                child.kill()
                await asyncio.to_thread(child.wait, timeout=5)
            await manager.close_all()

    asyncio.run(run())


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="kernel CPU throttling")
def test_session_cpu_quota_throttles_busy_process():
    from aerobrowse.runtime import ResourcePool

    pool = ResourcePool(ResourceLimits(cpu_percent=10))
    group = pool.session()
    child = subprocess.Popen(
        [sys.executable, "-c", "import sys;sys.stdin.readline();\nwhile True: pass"],
        stdin=subprocess.PIPE,
    )
    try:
        group.attach(child.pid)
        child.stdin.write(b"go\n")
        child.stdin.flush()
        assert (group.path / "cpu.max").read_text().strip() == "10000 100000"
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            stats = dict(
                line.split()
                for line in (group.path / "cpu.stat").read_text().splitlines()
            )
            if int(stats["nr_throttled"]) >= 2:
                break
            time.sleep(0.05)
        assert int(stats["nr_throttled"]) >= 2
    finally:
        group.kill()
        child.wait(timeout=5)
        child.stdin.close()
        group.close()
        pool.close()
