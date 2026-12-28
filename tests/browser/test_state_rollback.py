"""A rejected cookie must undo earlier cookies and storage in a real browser."""

import asyncio
import copy
import json
import os
import sys
import time

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from playwright.sync_api import sync_playwright

from aerobrowse.actions import ActionContext
from aerobrowse.errors import AeroError
from aerobrowse.fidelity import FidelityEngine
from aerobrowse.security import NetworkPolicy


@pytest.mark.browser
@pytest.mark.parametrize("backend", ["python", "native"])
def test_cookie_rejection_restores_state(backend, site):
    environment = {
        **os.environ,
        "AEROBROWSE_ENABLE_SENSITIVE_TOOLS": "1",
        "AEROBROWSE_ALLOW_NETWORKS": "127.0.0.1/32",
        "AEROBROWSE_NATIVE_ALLOW_NETWORKS": "127.0.0.1/32",
    }
    if backend == "native":
        command = os.environ["AEROBROWSE_NATIVE_BINARY"]
        args = ["native-mcp"]
        with sync_playwright() as pw:
            environment["AEROBROWSE_CHROMIUM"] = pw.chromium.executable_path
    else:
        command, args = sys.executable, ["-m", "aerobrowse.mcp_server"]

    async def run():
        parameters = StdioServerParameters(command=command, args=args, env=environment)
        async with (
            stdio_client(parameters) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()

            async def call(tool, **arguments):
                result = await client.call_tool("browser_" + tool, arguments)
                return result.structuredContent

            page = await call("navigate", url=site, force_js=True)
            assert page["success"], page
            sid = page["session_id"]
            try:
                for area in ("local", "session"):
                    result = await call(
                        "storage",
                        session_id=sid,
                        area=area,
                        action="set",
                        key="original",
                        value=area,
                    )
                    assert result["success"], result
                assert (
                    await call(
                        "cookies",
                        session_id=sid,
                        action="set",
                        name="kept",
                        value="before",
                    )
                )["success"]
                original = (await call("session_state", session_id=sid))["state"]
                changed = copy.deepcopy(original)
                changed["local"] = {"changed": "local"}
                changed["session"] = {"changed": "session"}
                changed["cookies"][0]["value"] = "after"
                changed["cookies"].append(
                    {
                        "name": "new_cookie",
                        "value": "new",
                        "path": "/",
                        "httpOnly": True,
                        "secure": False,
                        "sameSite": "Lax",
                    }
                )
                changed["cookies"].append(
                    {
                        "name": "too_big",
                        "value": "x" * 5000,
                        "path": "/",
                        "httpOnly": False,
                        "secure": False,
                        "sameSite": "Lax",
                    }
                )
                rejected = await call(
                    "session_state", session_id=sid, action="import", state=changed
                )
                assert not rejected["success"], rejected
                restored = await call("session_state", session_id=sid)
                assert restored["success"], restored
                assert restored["state"] == original
            finally:
                await call("close", session_id=sid)

    asyncio.run(run())


@pytest.mark.browser
@pytest.mark.parametrize("rollback_fails", [False, True])
def test_storage_failure_restores_state_or_closes_session(site, rollback_fails):
    engine = FidelityEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    try:
        assert engine.navigate(site)["success"]
        original = {
            "version": 1,
            "origin": site,
            "local": {"saved": "before"},
            "session": {"saved": "session"},
            "cookies": [],
        }
        assert engine.session_state("import", original)["success"]
        context = ActionContext(
            engine.current_page, world_name="AeroBrowse portable data"
        )
        try:
            # Inject the renderer's Storage failure at the real write boundary.
            context._evaluate(
                """(() => {
                const setItem = Storage.prototype.setItem;
                Storage.prototype.setItem = function(key, value) {
                    if (key === 'reject' || ("""
                + str(rollback_fails).lower()
                + """ && key === 'saved'))
                        throw new DOMException('Injected quota failure', 'QuotaExceededError');
                    return setItem.call(this, key, value);
                };
                return true;
            })()"""
            )
            changed = {**original, "local": {"changed": "after", "reject": "quota"}}
            with pytest.raises(AeroError) as error:
                engine.session_state("import", changed)
            if rollback_fails:
                assert error.value.code == "STATE_ROLLBACK_FAILED"
                assert engine.current_page is None and engine.browser is None
            else:
                assert error.value.code == "STORAGE_FAILED"
                assert engine.session_state()["state"] == original
        finally:
            if engine.current_page:
                context.close()
    finally:
        engine.close()


@pytest.mark.browser
def test_navigation_during_import_closes_changed_session(site):
    engine = FidelityEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    try:
        assert engine.navigate(site)["success"]
        state = engine.session_state()["state"]
        evaluate = engine._portable

        def navigate_after_prepare(arguments):
            value = evaluate(arguments)
            if arguments.get("action") == "import":
                engine.current_page.goto(site + "/form")
            return value

        engine._portable = navigate_after_prepare
        with pytest.raises(AeroError) as error:
            engine.session_state("import", state)
        assert error.value.code == "STATE_ROLLBACK_FAILED"
        assert engine.current_page is None and engine.browser is None
    finally:
        engine.close()


@pytest.mark.browser
def test_cookie_rollback_preserves_expiry_and_unrelated_paths(site):
    engine = FidelityEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    try:
        assert engine.navigate(site)["success"]
        session = engine.current_context.new_cdp_session(engine.current_page)
        try:
            for name, path in (("persistent", "/hidden"), ("untouched", "/other")):
                result = session.send(
                    "Network.setCookie",
                    {
                        "url": site + "/",
                        "name": name,
                        "value": "original",
                        "path": path,
                        "expires": time.time() + 3600,
                        "httpOnly": True,
                        "sameSite": "Strict",
                        "priority": "High",
                    },
                )
                assert result["success"]
            partitioned = session.send(
                "Network.setCookie",
                {
                    "url": site + "/",
                    "name": "persistent",
                    "value": "partitioned-original",
                    "path": "/hidden",
                    "secure": True,
                    "httpOnly": True,
                    "sameSite": "None",
                    "partitionKey": {
                        "topLevelSite": "https://example.test",
                        "hasCrossSiteAncestor": True,
                    },
                },
            )
            assert partitioned["success"]
            previous = session.send("Network.getAllCookies")["cookies"]
            assert any("partitionKey" in cookie for cookie in previous)
            state = engine.session_state()["state"]
            state["cookies"] = [
                {
                    "name": "persistent",
                    "value": "changed",
                    "path": "/hidden",
                    "secure": False,
                    "httpOnly": False,
                    "sameSite": "Lax",
                },
                {
                    "name": "rejected",
                    "value": "x" * 5000,
                    "path": "/",
                    "secure": False,
                    "httpOnly": False,
                    "sameSite": "Lax",
                },
            ]
            with pytest.raises(AeroError) as error:
                engine.session_state("import", state)
            assert error.value.code == "COOKIE_FAILED", str(error.value.__cause__)
            current = session.send("Network.getAllCookies")["cookies"]
            assert sorted(
                json.dumps(cookie, sort_keys=True) for cookie in current
            ) == sorted(json.dumps(cookie, sort_keys=True) for cookie in previous)
        finally:
            session.detach()
    finally:
        engine.close()
