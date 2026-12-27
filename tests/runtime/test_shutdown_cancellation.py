"""Cancellation must not abandon termination of real prepared/active workers."""

import asyncio
import os
import threading

import psutil
import pytest

from aerobrowse.errors import AeroError
from aerobrowse.sessions import SessionManager


@pytest.mark.parametrize("prepared", [True, False], ids=["prepared", "active"])
def test_cancelled_shutdown_waiters_do_not_release_pool_early(monkeypatch, prepared):
    async def run():
        manager = SessionManager(max_sessions=1)
        if prepared:
            await manager.prepare()
            worker = manager._prepared_worker
            assert worker is not None
        else:
            sid = await manager.create("owner")
            result = await manager.call("owner", sid, "snapshot")
            assert result["error"]["code"] == "NO_ACTIVE_PAGE"
            worker = manager._sessions[sid].worker
        pid = worker.pid
        directory = worker.directory.name
        entered, release = threading.Event(), threading.Event()
        terminate = worker.terminate

        def gated_termination():
            entered.set()
            assert release.wait(15), "test did not release termination gate"
            terminate()

        monkeypatch.setattr(worker, "terminate", gated_termination)
        waiters = [asyncio.create_task(manager.close_all())]
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            assert psutil.pid_exists(pid)
            for _ in range(2):
                current = waiters[-1]
                current.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await current
                waiters.append(asyncio.create_task(manager.close_all()))
                await asyncio.sleep(0.05)
                assert not waiters[-1].done(), (
                    "shutdown abandoned in-flight termination"
                )
                assert not manager.pool.closed, "pool released before worker reaping"
            with pytest.raises(AeroError, match="shut down"):
                await manager.create("new-owner")
            release.set()
            await asyncio.wait_for(waiters[-1], 10)
            await manager.close_all()
            assert manager.pool.closed
            assert manager.active_sessions == 0
            assert manager._prepared_worker is None
            assert not manager._cleanup_tasks
            assert not psutil.pid_exists(pid)
            assert not os.path.exists(directory)
        finally:
            release.set()
            await asyncio.gather(*waiters, return_exceptions=True)
            await asyncio.to_thread(terminate)
            await manager.close_all()

    asyncio.run(run())


def test_prepared_shutdown_failure_remains_visible_to_later_callers(monkeypatch):
    async def run():
        manager = SessionManager()
        await manager.prepare()
        worker = manager._prepared_worker
        assert worker is not None
        terminate = worker.terminate

        def fail_termination():
            raise AeroError("WORKER_TERMINATION_FAILED", "Test termination failure")

        monkeypatch.setattr(worker, "terminate", fail_termination)
        try:
            for _ in range(2):
                with pytest.raises(AeroError) as caught:
                    await manager.close_all()
                assert caught.value.code == "WORKER_TERMINATION_FAILED"
                assert not manager.pool.closed
                assert manager.closed
        finally:
            await asyncio.to_thread(terminate)
            manager.pool.close()

    asyncio.run(run())
