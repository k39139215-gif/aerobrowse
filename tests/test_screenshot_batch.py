"""One browser process, separate state for every screenshot."""

import asyncio
import struct
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import pytest

from aerobrowse import AeroBrowser
from aerobrowse.errors import AeroError
from aerobrowse.security import NetworkPolicy


def test_batch_executable_requires_matching_build(tmp_path):
    from aerobrowse.fidelity import _batch_executable

    chromium = tmp_path / "chromium-123" / "chrome-linux64" / "chrome"
    for build in (122, 123):
        shell = (
            tmp_path
            / f"chromium_headless_shell-{build}"
            / "chrome-headless-shell-linux64"
            / "chrome-headless-shell"
        )
        shell.parent.mkdir(parents=True)
        shell.touch()
        expected = chromium if build == 122 else shell
        assert _batch_executable(str(chromium)) == str(expected)
    assert _batch_executable("custom/chrome") == "custom/chrome"


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
def test_concurrent_full_page_uses_one_browser_and_closes_contexts(site):
    from playwright.sync_api import BrowserType

    from aerobrowse.fidelity import FidelityEngine

    engine = FidelityEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    launch = BrowserType.launch
    with patch.object(
        BrowserType, "launch", autospec=True, side_effect=launch
    ) as launches:
        try:
            engine.start_browser(screenshot_batch=True)
            browser = engine.browser
            images = {}
            for additions in ([(1, site + "/form"), (2, site + "/form")], []):
                index, png = engine.capture_next(
                    additions, concurrency=2, viewport=(320, 32), full_page=True
                )
                images[index] = png
                assert len(browser.contexts) == 2 - len(images)
                assert browser.is_connected()
            launches.assert_called_once()
            assert set(images) == {1, 2}
            for image in images.values():
                assert image.startswith(b"\x89PNG\r\n\x1a\n")
                assert struct.unpack(">I", image[20:24])[0] > 32
        finally:
            engine.close()
        assert not browser.is_connected()


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
def test_failure_cancels_sibling_and_closes_contexts():
    from aerobrowse.fidelity import FidelityEngine

    cancelled = []

    async def capture(child, page, url, full_page):
        if url.endswith("/abort"):
            raise AeroError("NAVIGATION_FAILED", "Test failure")
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(url)

    engine = FidelityEngine()
    try:
        engine.start_browser(screenshot_batch=True)
        with (
            patch.object(FidelityEngine, "_capture_page", capture),
            pytest.raises(AeroError) as error,
        ):
            engine.capture_next(
                [(1, "https://example.org/pending"), (2, "https://example.org/abort")],
                concurrency=2,
                viewport=None,
                full_page=False,
            )
        assert error.value.code == "NAVIGATION_FAILED"
        assert cancelled == ["https://example.org/pending"]
        assert not engine.browser.contexts
        assert not engine._captures
    finally:
        engine.close()


def test_worker_rejects_oversized_window():
    from aerobrowse.fidelity import FidelityEngine

    engine = FidelityEngine()
    engine.browser = object()
    with pytest.raises(AeroError) as error:
        engine.capture_next(
            [(i, "https://example.org") for i in range(6)],
            concurrency=5,
            viewport=None,
            full_page=False,
        )
    assert error.value.code == "INVALID_ARGUMENT"


@pytest.mark.parametrize("jobs", [False, True, 0, -1, 6, 1.5, "2", None])
def test_invalid_concurrency_before_dispatch(tmp_path, jobs):
    with patch.object(AeroBrowser, "_call") as call, pytest.raises(AeroError) as error:
        AeroBrowser.screenshot_batch(
            ["https://example.org"], tmp_path / "new", concurrency=jobs
        )
    assert error.value.code == "INVALID_ARGUMENT"
    call.assert_not_called()
    assert not (tmp_path / "new").exists()


@pytest.mark.parametrize("flag", ["-j", "--concurrency"])
def test_concurrency_cli(flag, monkeypatch, tmp_path):
    from aerobrowse.cli import main

    args = ["aerobrowse", "fetch", "https://example.org", flag, "5"]
    with patch.object(AeroBrowser, "screenshot_batch", return_value={}) as batch:
        monkeypatch.setattr(sys, "argv", args)
        with pytest.raises(SystemExit) as error:
            main()
        assert error.value.code == 2
        monkeypatch.setattr(sys, "argv", [*args, "--screenshot-dir", str(tmp_path)])
        main()
        assert batch.call_args.kwargs["concurrency"] == 5
        for value in ["0", "6"]:
            monkeypatch.setattr(
                sys, "argv", [*args[:-1], value, "--screenshot-dir", str(tmp_path)]
            )
            with pytest.raises(SystemExit) as error:
                main()
            assert error.value.code == 2
        batch.assert_called_once()


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
@pytest.mark.parametrize("jobs", [2, 5])
def test_concurrent_batch_overlaps_and_preserves_order(tmp_path, jobs):
    barrier = threading.Barrier(jobs, timeout=12)
    lock = threading.Lock()
    active = peak = 0
    observed = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            nonlocal active, peak
            if self.path not in ("/red", "/blue"):
                self.send_error(404)
                return
            with lock:
                active += 1
                peak = max(peak, active)
            try:
                barrier.wait()
                observed.append(self.headers.get("Cookie"))
                color = self.path[1:]
                raw = f"""<body style="background:{color}"><script>
                  if(document.cookie || localStorage.seen || sessionStorage.seen || window.name)
                    document.body.style.background = "black";
                  document.cookie="seen=yes"; localStorage.seen=sessionStorage.seen=window.name="yes";
                </script></body>""".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(raw)
            finally:
                with lock:
                    active -= 1

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        paths = ["/red", "/blue", "/blue", "/red"] + (["/red"] if jobs == 5 else [])
        try:
            report = AeroBrowser.screenshot_batch(
                [base + path for path in paths],
                tmp_path,
                concurrency=jobs,
                viewport=(120, 80),
                policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
            )
        finally:
            server.shutdown()
            thread.join(timeout=5)
    assert peak == jobs and observed == [None] * len(paths)
    assert [p["file"] for p in report["pages"]] == [
        f"{i:04d}.png" for i in range(1, len(paths) + 1)
    ]
    first, second, third, fourth, *rest = [
        (tmp_path / p["file"]).read_bytes() for p in report["pages"]
    ]
    assert first == fourth != second == third
    assert all(image == first for image in rest)


def test_batch_requires_quota(tmp_path):
    with (
        patch("aerobrowse.runtime.ResourcePool.enforced", False),
        patch("aerobrowse.runtime.ProcessWorker.call") as call,
        pytest.raises(AeroError) as error,
    ):
        AeroBrowser.screenshot_batch(["https://example.org"], tmp_path)
    assert error.value.code == "RESOURCE_ISOLATION_UNAVAILABLE"
    call.assert_not_called()


def test_cli_rejects_multiple_urls_without_batch():
    proc = subprocess.run(
        [sys.executable, "-m", "aerobrowse.cli", "fetch", "a", "b"],
        capture_output=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 2
    assert b"--screenshot-dir" in proc.stderr


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
def test_batch_reuses_browser_without_sharing_state(tmp_path):
    from benchmarks.compatibility.fixtures import fixture_servers

    html = """<body><h1 id="status">Waiting</h1><script>
    const dirty = document.cookie || localStorage.getItem("seen") ||
        sessionStorage.getItem("seen") || window.name;
    document.querySelector("h1").textContent = dirty ? "Leaked" : "Clean";
    document.cookie = "seen=yes";
    localStorage.setItem("seen","yes");
    sessionStorage.setItem("seen","yes");
    window.name = "seen";
    </script></body>"""
    with fixture_servers({"/state": html}) as base:
        report = AeroBrowser.screenshot_batch(
            [base + "/state", base + "/state"],
            tmp_path,
            viewport=(480, 240),
            policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
        )
    assert len(report["pages"]) == 2
    assert report["boot_ms"] > 0
    first, second = [tmp_path / f"{i:04d}.png" for i in (1, 2)]
    assert first.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert first.read_bytes() == second.read_bytes()
    assert first.stat().st_mode & 0o077 == 0


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
@pytest.mark.parametrize("jobs", [1, 5])
def test_batch_blocks_destination_and_stops(site, tmp_path, jobs):
    with pytest.raises(AeroError) as error:
        AeroBrowser.screenshot_batch([site, site], tmp_path, concurrency=jobs)
    assert error.value.code == "BLOCKED_DESTINATION"
    assert not list(tmp_path.iterdir())


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
@pytest.mark.parametrize("jobs", [1, 2])
def test_batch_preserves_existing_output_and_closes(site, tmp_path, jobs):
    target = tmp_path / "0001.png"
    target.write_bytes(b"original")
    if jobs > 1:
        (tmp_path / "0002.png").write_bytes(b"another")
    with pytest.raises(AeroError) as error:
        AeroBrowser.screenshot_batch(
            [site + "/form", site + "/form"],
            tmp_path,
            concurrency=jobs,
            policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
        )
    assert error.value.code == "SCREENSHOT_WRITE_FAILED"
    assert target.read_bytes() == b"original"
    if jobs == 1:
        assert not (tmp_path / "0002.png").exists()
    else:
        assert (tmp_path / "0002.png").read_bytes() == b"another"


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
@pytest.mark.parametrize("jobs", [1, 5])
def test_batch_timeout_reaps_browser(site, tmp_path, jobs):
    import psutil

    original = AeroBrowser._call
    descendants = []

    def force_timeout(browser, operation, *args, **kwargs):
        if operation in {"capture_url", "capture_next"}:
            descendants.extend(
                psutil.Process(browser._worker.pid).children(recursive=True)
            )
            browser.request_timeout = 0.001
        return original(browser, operation, *args, **kwargs)

    with (
        patch.object(AeroBrowser, "_call", force_timeout),
        pytest.raises(AeroError) as error,
    ):
        AeroBrowser.screenshot_batch(
            [site + "/form"] * jobs,
            tmp_path,
            concurrency=jobs,
            policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
        )
    assert error.value.code == "TIMEOUT"
    assert descendants
    assert not psutil.wait_procs(descendants, timeout=5)[1]
    assert not list(tmp_path.iterdir())


def test_capture_uses_one_launch_and_closes_each_context():
    from unittest.mock import MagicMock

    from aerobrowse.fidelity import FidelityEngine

    engine = FidelityEngine()
    contexts = [MagicMock(), MagicMock()]
    with (
        patch("aerobrowse.fidelity.sys.platform", "linux"),
        patch("aerobrowse.fidelity.sync_playwright") as playwright,
        patch.object(engine.launcher, "create", return_value="/isolated"),
        patch.object(NetworkPolicy, "validate"),
        patch.object(
            FidelityEngine,
            "_open_page",
            side_effect=[
                MagicMock(**{"is_closed.return_value": False}) for _ in contexts
            ],
        ),
        patch.object(FidelityEngine, "screenshot", return_value=b"png"),
    ):
        launch = playwright.return_value.start.return_value.chromium.launch
        chromium = launch.return_value
        chromium.new_context.side_effect = contexts
        chromium.contexts = []
        try:
            engine.start_browser()
            for context in contexts:
                engine.capture_isolated(
                    "https://example.org", viewport=None, full_page=False
                )
                context.close.assert_called_once()
                chromium.close.assert_not_called()
            launch.assert_called_once()
            assert chromium.new_context.call_count == 2
        finally:
            engine.close()
        chromium.close.assert_called_once()
