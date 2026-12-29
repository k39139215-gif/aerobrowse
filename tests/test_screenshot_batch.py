"""One browser process, separate state for every screenshot."""

import subprocess
import sys
from unittest.mock import patch

import pytest

from aerobrowse import AeroBrowser
from aerobrowse.errors import AeroError
from aerobrowse.security import NetworkPolicy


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
def test_batch_blocks_destination_and_stops(site, tmp_path):
    with pytest.raises(AeroError) as error:
        AeroBrowser.screenshot_batch([site, site], tmp_path)
    assert error.value.code == "BLOCKED_DESTINATION"
    assert not list(tmp_path.iterdir())


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
def test_batch_preserves_existing_output_and_closes(site, tmp_path):
    target = tmp_path / "0001.png"
    target.write_bytes(b"original")
    with pytest.raises(AeroError) as error:
        AeroBrowser.screenshot_batch(
            [site + "/form", site + "/form"],
            tmp_path,
            policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
        )
    assert error.value.code == "SCREENSHOT_WRITE_FAILED"
    assert target.read_bytes() == b"original"
    assert not (tmp_path / "0002.png").exists()


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
def test_batch_timeout_reaps_browser(site, tmp_path):
    import psutil

    original = AeroBrowser._call
    descendants = []

    def force_timeout(browser, operation, *args, **kwargs):
        if operation == "capture_url":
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
            [site + "/form"],
            tmp_path,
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
