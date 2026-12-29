"""Explicit PNG output must go through the isolated browser."""

import json
import os
import struct
import subprocess
import sys
from unittest.mock import MagicMock, patch

import pytest

from aerobrowse import AeroBrowser
from aerobrowse.errors import AeroError
from aerobrowse.security import NetworkPolicy


def dimensions(png):
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert png[12:16] == b"IHDR"
    assert png.endswith(b"IEND\xaeB\x60\x82")
    return struct.unpack(">II", png[16:24])


def test_normal_fetch_preserves_turbo():
    with (
        AeroBrowser(default_mode="turbo") as browser,
        patch.object(browser, "_call", return_value={"success": True}) as call,
    ):
        browser.fetch("https://example.org")
        call.assert_called_once_with(
            "navigate",
            "https://example.org",
            force_fidelity=False,
            compact=False,
            max_tokens=None,
        )


@pytest.mark.parametrize(
    "options",
    [
        {"full_page": True},
        {"viewport": (800, 600)},
        {"screenshot": "a.jpg"},
        {"screenshot": "a.png", "viewport": (0, 1)},
        {"screenshot": "a.png", "viewport": (True, 1)},
        {"screenshot": "a.png", "viewport": (99999, 99999)},
        {"screenshot": "a.png", "full_page": 1},
    ],
)
def test_invalid_capture_before_dispatch(options):
    with AeroBrowser() as browser, patch.object(browser._worker, "call") as call:
        result = browser.fetch("https://example.org", **options)
        assert result["error"]["code"] == "INVALID_ARGUMENT"
        call.assert_not_called()


def test_no_quota_no_capture(tmp_path):
    path = tmp_path / "private.png"
    with (
        AeroBrowser() as browser,
        patch.object(browser._worker, "call") as call,
        patch.object(type(browser._pool), "enforced", False),
    ):
        result = browser.fetch("https://example.org", screenshot=path)
        assert result["error"]["code"] == "RESOURCE_ISOLATION_UNAVAILABLE"
        call.assert_not_called()
    assert not path.exists()


def test_cli_requires_screenshot_for_modifiers():
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "aerobrowse.cli",
            "fetch",
            "https://example.org",
            "--full-page",
        ],
        check=False,
        capture_output=True,
        timeout=10,
    )
    assert proc.returncode == 2
    assert b"requires --screenshot" in proc.stderr


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
def test_sdk_capture(site, tmp_path):
    path = tmp_path / "page.png"
    policy = NetworkPolicy(allow_networks=("127.0.0.1/32",))
    with AeroBrowser(default_mode="turbo", policy=policy) as browser:
        result = browser.fetch(site + "/form", screenshot=path, viewport=(400, 64))
        assert result["success"], result
        assert result["engine"] == "fidelity", result
        assert dimensions(path.read_bytes()) == (400, 64)
        assert path.stat().st_mode & 0o077 == 0
        assert dimensions(browser.screenshot()) == (400, 64)
        another = tmp_path / "full.png"
        png = browser.screenshot(another, full_page=True, viewport=(128, 32))
        assert another.read_bytes() == png
        assert dimensions(png)[1] > 32
        with pytest.raises(AeroError, match="output"):
            browser.screenshot(path)
        assert dimensions(path.read_bytes()) == (400, 64)


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
def test_cli_blocked_destination(site, tmp_path):
    path = tmp_path / "blocked.png"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "aerobrowse.cli",
            "fetch",
            site,
            "--screenshot",
            str(path),
            "--viewport",
            "320x240",
        ],
        check=False,
        capture_output=True,
        timeout=55,
    )
    assert proc.returncode == 1, proc.stderr
    assert json.loads(proc.stdout)["error"]["code"] == "BLOCKED_DESTINATION"
    assert not path.exists()


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux native Fidelity")
@pytest.mark.parametrize("command", ["fetch", "markdown"])
def test_native_cli_capture(command, site, tmp_path):
    from playwright.sync_api import sync_playwright

    binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
    if not binary:
        if os.environ.get("AEROBROWSE_NATIVE_REQUIRED") == "1":
            pytest.fail("missing native binary")
        pytest.skip("native integration job supplies executable")
    with sync_playwright() as pw:
        chrome = os.environ.get("AEROBROWSE_TEST_CHROMIUM", pw.chromium.executable_path)
    path = tmp_path / "native.png"
    args = [
        binary,
        command,
        site + "/form",
        "--screenshot",
        str(path),
        "--viewport",
        "128x32",
    ]
    if command == "markdown":
        args.append("--full-page")
    proc = subprocess.run(
        args,
        env={
            **os.environ,
            "AEROBROWSE_CHROMIUM": chrome,
            "AEROBROWSE_NATIVE_ALLOW_NETWORKS": "127.0.0.1/32",
        },
        check=False,
        capture_output=True,
        timeout=55,
    )
    assert proc.returncode == 0, (proc.stderr, proc.stdout[:200])
    assert b"Original" in proc.stdout
    width, height = dimensions(path.read_bytes())
    assert path.stat().st_mode & 0o077 == 0
    if command == "fetch":
        assert (width, height) == (128, 32)
    else:
        assert height > 32


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
def test_explicit_screenshot_after_static_fetch(site, tmp_path):
    policy = NetworkPolicy(allow_networks=("127.0.0.1/32",))
    with AeroBrowser(default_mode="turbo", policy=policy) as browser:
        result = browser.fetch(site + "/form")
        assert result["success"], result
        assert browser.active_engine == "turbo"
        assert dimensions(
            browser.screenshot(tmp_path / "after.png", viewport=(320, 240))
        ) == (320, 240)
        assert browser.active_engine == "fidelity"


def test_capture_preserves_read_cursor():
    from aerobrowse.views import SnapshotViews

    views = SnapshotViews()
    page = views.run(
        "navigate",
        {"max_tokens": 1024},
        ("a" * 32, "b" * 32),
        lambda: {"success": True, "markdown": "hello world " * 4000, "actions": []},
    )
    assert page["success"]
    cursor = views.current.cursor
    assert cursor
    views.run("screenshot", {}, None, lambda: {"success": True})
    assert views.current.cursor == cursor


def test_full_page_pixel_limit():
    from aerobrowse.fidelity import FidelityEngine

    engine = FidelityEngine()
    page = MagicMock()
    engine.current_page = page
    paint = MagicMock()
    paint.send.side_effect = [
        {"frameTree": {"frame": {"id": "main"}}},
        {"executionContextId": 1},
        {"result": {"value": True}},
    ]
    client = MagicMock()
    page.context.new_cdp_session.side_effect = [paint, client]
    client.send.return_value = {"cssContentSize": {"width": 4096, "height": 4097}}
    with (
        patch.object(engine, "_ensure_page", return_value=page),
        pytest.raises(AeroError) as error,
    ):
        engine.screenshot(full_page=True)
    assert error.value.code == "RESPONSE_TOO_LARGE"
    paint.detach.assert_called_once()
    client.detach.assert_called_once()
    page.screenshot.assert_not_called()


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
def test_viewport_applies_before_scripts_and_capture_keeps_cursor(tmp_path):
    from benchmarks.compatibility.fixtures import fixture_servers

    html = (
        """<main><h1 id="width"></h1><script>
    document.getElementById('width').textContent = 'Width is ' + innerWidth
    </script><p>"""
        + "test content " * 2200
        + "</p></main>"
    )
    with (
        fixture_servers({"/report": html}) as base,
        AeroBrowser(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))) as browser,
    ):
        page = browser.fetch(
            base + "/report",
            screenshot=tmp_path / "report.png",
            viewport=(777, 300),
            max_tokens=1024,
        )
        assert page["success"], page
        assert "Width is 777" in page["markdown"]
        assert browser.snapshot(cursor=page["next_cursor"], max_tokens=1024)["success"]


def test_capture_waits_in_isolated_world_before_png():
    from aerobrowse.fidelity import FidelityEngine

    engine = FidelityEngine()
    page = MagicMock()
    engine.current_page = page
    events = []
    page.screenshot.side_effect = lambda **kw: events.append("png") or b"png"
    with (
        patch.object(engine, "_ensure_page", return_value=page),
        patch("aerobrowse.fidelity.ActionContext") as context,
    ):
        world = context.return_value
        world._evaluate.side_effect = lambda *a, **kw: events.append("ready")
        engine.screenshot()
        assert events == ["ready", "png"]
        assert context.call_args.kwargs["install_actions"] is False
        assert world._evaluate.call_args.kwargs["await_promise"] is True
        world.close.assert_called_once()


@pytest.mark.parametrize("stalled", [False, True])
def test_paint_wait_orders_fonts_and_frames_and_bounds_stalls(stalled):
    from importlib.resources import files

    script = files("aerobrowse").joinpath("screenshot_ready.js").read_text("utf-8")
    node = files("playwright").joinpath(
        "driver", "node.exe" if os.name == "nt" else "node"
    )
    harness = """
    const events = [];
    const document = {fonts: {ready: new Promise(resolve => {
        if (!STALLED) setTimeout(() => {events.push('fonts'); resolve(document.fonts)}, 20)
    })}};
    const requestAnimationFrame = callback => setImmediate(() => {
        events.push('frame'); callback();
    });
    """
    proc = subprocess.run(
        [
            str(node),
            "-e",
            harness.replace("STALLED", json.dumps(stalled))
            + "Promise.resolve("
            + script
            + ").then(() => console.log(JSON.stringify(events)))",
        ],
        capture_output=True,
        check=True,
        timeout=6,
    )
    assert json.loads(proc.stdout) == ([] if stalled else ["fonts", "frame", "frame"])
