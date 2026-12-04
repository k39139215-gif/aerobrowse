import asyncio

from aerobrowse.runtime import ResourceLimits
from aerobrowse.sessions import SessionManager


def test_prepared_worker_has_no_active_page_and_never_passes_used_state_between_owners(
    site,
):
    async def run():
        manager = SessionManager(
            allow_networks=("127.0.0.1/32",),
            resource_limits=ResourceLimits(processes=256),
        )
        try:
            await manager.prepare()
            prepared = manager._prepared_worker
            assert prepared is not None
            first_pid = prepared.pid
            first = await manager.create("first-owner")
            assert manager._sessions[first].worker is prepared
            empty = await manager.call("first-owner", first, "snapshot")
            assert empty["error"]["code"] == "NO_ACTIVE_PAGE"
            page = await manager.call("first-owner", first, "navigate", site + "/form")
            assert page["success"], page
            denied = await manager.call("other-owner", first, "snapshot")
            assert denied["error"]["code"] == "SESSION_NOT_FOUND"
            assert (await manager.close("first-owner", first))["success"]
            assert manager._prepared_worker is not None
            assert manager._prepared_worker.pid != first_pid
            second = await manager.create("second-owner")
            empty = await manager.call("second-owner", second, "snapshot")
            assert empty["error"]["code"] == "NO_ACTIVE_PAGE"
        finally:
            await manager.close_all()
        assert manager._prepared_worker is None
        assert manager.active_sessions == 0

    asyncio.run(run())
