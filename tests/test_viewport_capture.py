"""Viewport dependency waits, batch fan-out and lossless PNG fast path."""

import asyncio
import base64
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from playwright.sync_api import Error as PlaywrightError

from aerobrowse.errors import AeroError
from aerobrowse.fidelity import FidelityEngine
from aerobrowse.security import NetworkPolicy


def test_only_active_css_and_visible_images_delay_viewport():
    script = files("aerobrowse").joinpath("screenshot_ready.js").read_text("utf-8")
    node = files("playwright").joinpath(
        "driver", "node.exe" if sys.platform == "win32" else "node"
    )
    fixture = """
    const events = [], innerWidth=500, innerHeight=300;
    const matchMedia=q=>({matches:q!=="print"});
    const getComputedStyle=i=>({visibility:i.hidden?"hidden":"visible",display:"block",opacity:"1"});
    const sheet={rel:"stylesheet",media:"screen",sheet:null,addEventListener(type,cb){
        if(type==="load")setTimeout(()=>{events.push("css");this.sheet={};cb()},15);
    }, removeEventListener(){}};
    const img=(top,hidden=false)=>({hidden,complete:false,src:"x",currentSrc:"x",
        getClientRects:()=>[{}],
        getBoundingClientRect:()=>({left:1,right:50,top,bottom:top+20,width:49,height:20}),
        decode:()=>new Promise(resolve=>setTimeout(()=>{events.push("decode"+top);resolve()},5))});
    const document={readyState:"interactive",scripts:[],images:[img(10),img(301),img(15,true)],
      querySelectorAll:()=>[sheet,{...sheet,media:"print"},{...sheet,disabled:true}],
      fonts:{get ready(){events.push("fonts");return Promise.resolve()}}};
    const requestAnimationFrame=cb=>setImmediate(()=>{events.push("frame");cb()});
    """
    result = subprocess.run(
        [
            str(node),
            "-e",
            fixture
            + script
            + "\nwaitForScreenshot(true).then(ok=>console.log(JSON.stringify({ok,events})))",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=6,
    )
    value = json.loads(result.stdout)
    assert value["ok"]
    events = value["events"]
    assert events[0] == "css" and events[-2:] == ["frame", "frame"]
    assert sorted(events[1:-2]) == ["decode10", "fonts"]


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
@pytest.mark.parametrize("async_controls", [False, True, "after-load"])
def test_viewport_decodes_visible_image_before_offscreen_load(async_controls):
    from aerobrowse.fidelity import _fast_png

    pending = threading.Event()
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                mime = "text/html"
                body = b"""<!doctype html><body style="margin:0">
                    <img style="display:block" src="/visible">
                    <img style="position:absolute;top:900px" src="/below">"""
                if async_controls == "after-load":
                    body = b"""<!doctype html><img src="/visible"><script>
                        window.onload = () => {
                            let script = document.createElement("script");
                            script.src = "/controls";
                            document.head.appendChild(script);
                        };
                    </script>"""
                    pending.set()
                elif async_controls:
                    body += b'<script async src="/controls"></script>'
            elif self.path == "/controls":
                pending.wait(2)
                release.wait(0.35)
                mime = "application/javascript"
                body = b'document.body.appendChild(document.createElement("button"))'
            else:
                mime = "image/svg+xml"
                body = (
                    b'<svg xmlns="http://www.w3.org/2000/svg" width="70" height="40"/>'
                )
                if self.path == "/below":
                    pending.set()
                    release.wait(6)
                elif self.path == "/visible":
                    pending.wait(2)
                    if not async_controls:
                        release.wait(0.25)
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    async def capture(client, clip, limit):
        state = await client.send(
            "Runtime.evaluate",
            {
                "expression": """[document.readyState, document.images[0].naturalWidth,
                                 !!document.images[1]?.complete, !!document.querySelector('button')]""",
                "returnByValue": True,
            },
        )
        assert pending.is_set()
        expected = "complete" if async_controls == "after-load" else "interactive"
        assert state["result"]["value"] == [expected, 70, False, bool(async_controls)]
        return await _fast_png(client, clip, limit)

    engine = FidelityEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            engine.start_browser(screenshot_batch=True)
            with patch("aerobrowse.fidelity._fast_png", side_effect=capture) as encoder:
                _, png = engine.capture_next(
                    [(1, f"http://127.0.0.1:{server.server_port}/")],
                    concurrency=2,
                    viewport=(320, 180),
                    full_page=False,
                )
                encoder.assert_awaited_once()
                assert png.startswith(b"\x89PNG")
        finally:
            release.set()
            engine.close()
            server.shutdown()
            thread.join(timeout=5)


@pytest.mark.parametrize("retry", [True, False])
def test_sync_deadline_waits_for_load_and_retries_once(retry):
    engine = FidelityEngine()
    page = engine.current_page = MagicMock()
    with (
        patch.object(engine, "_ensure_page", return_value=page),
        patch("aerobrowse.fidelity.ActionContext") as world,
    ):
        world.return_value._evaluate.side_effect = [False, retry]
        page.screenshot.return_value = b"png"
        if retry:
            assert engine.screenshot() == b"png"
        else:
            with pytest.raises(AeroError) as error:
                engine.screenshot()
            assert error.value.code == "SCREENSHOT_FAILED"
            page.screenshot.assert_not_called()
        page.wait_for_load_state.assert_called_once_with("load", timeout=20000)
        assert world.return_value._evaluate.call_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("full_page", [False, True])
async def test_async_readiness_retries_before_encoding(full_page):
    engine = FidelityEngine()
    page = MagicMock()
    engine._brokers[page] = MagicMock()
    events = []
    ready = iter([False, True])

    async def send(command, params=None):
        events.append(command)
        if command == "Page.getFrameTree":
            return {"frameTree": {"frame": {"id": "main"}}}
        if command == "Page.createIsolatedWorld":
            return {"executionContextId": 1}
        if command == "Runtime.evaluate":
            return {"result": {"value": next(ready)}}
        if command == "Page.getLayoutMetrics":
            return {"cssContentSize": {"width": 300, "height": 600}}
        if command == "Page.captureScreenshot":
            assert params["optimizeForSpeed"] is True
            return {"data": base64.b64encode(b"png").decode()}
        raise AssertionError(command)

    with (
        patch.object(engine.policy, "validate"),
        patch("playwright.async_api.Page") as api,
        patch("playwright.async_api.CDPSession") as session,
    ):
        target = api.return_value
        target.goto = AsyncMock()
        target.wait_for_load_state = AsyncMock(
            side_effect=lambda *a, **kw: events.append("load")
        )
        target.screenshot = AsyncMock(return_value=b"png")
        session.return_value.send = send
        assert (
            await engine._capture_page(page, "https://example.org", full_page) == b"png"
        )
        assert target.goto.await_args.kwargs["wait_until"] == (
            "load" if full_page else "domcontentloaded"
        )
        assert events.count("Runtime.evaluate") == 2
        target.wait_for_load_state.assert_awaited_once_with("load", timeout=20000)
        assert events.index("Runtime.evaluate") < events.index("load")
        if not full_page:
            assert events[-1] == "Page.captureScreenshot"


@pytest.mark.asyncio
async def test_fast_png_falls_back_for_unsupported_encoder():
    from aerobrowse.fidelity import _fast_png

    client = MagicMock()
    client.send = AsyncMock(
        side_effect=PlaywrightError("Invalid parameters: optimizeForSpeed")
    )
    assert await _fast_png(client, None, 4000000) is None
    client.send.assert_awaited_once()
    client.send = AsyncMock(
        return_value={"data": base64.b64encode(b"oversize").decode()}
    )
    assert await _fast_png(client, None, 4) is None


def test_page_slots_are_local_and_executor_is_owned_by_batch():
    owner = FidelityEngine()
    owner.browser = MagicMock()
    first = owner._capture_child()
    second = owner._capture_child()
    try:
        assert first._broker_slots is not second._broker_slots
        assert first._broker_slots._value == second._broker_slots._value == 6
        executor = first._broker_executor
        assert executor is second._broker_executor
        assert executor._max_workers == 24
        first.browser = None
        first.close()
        assert executor.submit(int, "7").result(timeout=2) == 7
    finally:
        second.browser = None
        second.close()
        owner.close()
    with pytest.raises(RuntimeError):
        executor.submit(int, "5")


@pytest.mark.asyncio
async def test_closing_page_discards_queued_requests_and_keeps_sibling_running():
    owner = FidelityEngine()
    owner.browser = MagicMock()
    first, second = owner._capture_child(), owner._capture_child()
    gate = threading.Event()
    loop = asyncio.get_running_loop()
    started = asyncio.Queue()

    def hold(url, **kwargs):
        loop.call_soon_threadsafe(started.put_nowait, threading.current_thread().name)
        gate.wait(5)

    request = MagicMock(url="https://example.org/", method="GET", post_data_buffer=None)
    with (
        patch.object(first.transport, "_browser_request", side_effect=hold) as sent,
        patch.object(second.transport, "_browser_request", return_value="ok"),
    ):
        tasks = [
            asyncio.create_task(first._broker_request(request, {})) for _ in range(7)
        ]
        try:
            for _ in range(6):
                assert (await asyncio.wait_for(started.get(), 3)).startswith(
                    "aero-broker"
                )
            assert (
                await asyncio.wait_for(second._broker_request(request, {}), 2) == "ok"
            )
            first.browser = None
            first.close()
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 2)
            assert sent.call_count == 6 and all(task.cancelled() for task in tasks)
        finally:
            gate.set()
            first.browser = second.browser = None
            first.close()
            second.close()
            owner.close()
