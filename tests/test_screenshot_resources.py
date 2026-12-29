"""Opt-in filtering for isolated screenshot batches only."""

import asyncio
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from aerobrowse import AeroBrowser
from aerobrowse.cli import main
from aerobrowse.errors import AeroError
from aerobrowse.security import NetworkPolicy


@pytest.mark.parametrize(
    "bad",
    ["", " ", "media,", ",font", "script", "media,,tracker", "all", True, ["media"], 1],
)
def test_invalid_filter_before_dispatch(tmp_path, bad):
    with patch.object(AeroBrowser, "_call") as call, pytest.raises(AeroError) as exc:
        AeroBrowser.screenshot_batch(
            ["https://example.org"], tmp_path / "new", block_resources=bad
        )
    assert exc.value.code == "INVALID_ARGUMENT"
    assert not (tmp_path / "new").exists()
    call.assert_not_called()


def test_cli_filter_only_for_batches(monkeypatch, tmp_path):
    args = ["aerobrowse", "fetch", "https://example.org", "--block-resources"]
    with patch.object(AeroBrowser, "screenshot_batch", return_value={}) as batch:
        for bad in [
            [],
            ["font"],
            ["tracker", "--screenshot", "one.png"],
            ["unknown", "--screenshot-dir", str(tmp_path)],
        ]:
            monkeypatch.setattr(sys, "argv", [*args, *bad])
            with pytest.raises(SystemExit) as error:
                main()
            assert error.value.code == 2
        batch.assert_not_called()
        monkeypatch.setattr(
            sys,
            "argv",
            [*args, "media,font,tracker", "--screenshot-dir", str(tmp_path), "-j", "5"],
        )
        main()
        assert batch.call_args.kwargs["block_resources"] == "media,font,tracker"
        assert batch.call_args.kwargs["concurrency"] == 5


def test_tracker_matching_and_resource_selection():
    from aerobrowse.screenshots import ResourceFilter

    f = ResourceFilter(" Tracker, media, MEDIA ")
    for host in [
        "google-analytics.com",
        "sub.GOOGLE-analytics.com.:443",
        "www.googletagmanager.com",
        "ad.doubleclick.net",
        "pagead2.googlesyndication.com",
    ]:
        assert f.blocks("script", f"https://{host}/tag")
    for url in [
        "https://notgoogle-analytics.com/a",
        "https://doubleclick.net.example.org/",
        "https://example.org/?site=google-analytics.com",
        "https://example.org/video.mp4",
    ]:
        assert not f.blocks("fetch", url)
    assert not f.blocks("document", "https://ad.doubleclick.net/")
    assert not f.blocks("image", "https://example.org/picture")
    assert not f.blocks("font", "https://example.org/font")
    assert f.blocks("media", "https://example.org/stream")
    assert f.counts == {"tracker": 5, "media": 1}


def test_filtered_routes_never_reach_transport():
    from aerobrowse.fidelity import FidelityEngine
    from aerobrowse.screenshots import ResourceFilter

    engine = FidelityEngine()
    engine._batch_filter = ResourceFilter("font,media,tracker")
    req = SimpleNamespace(
        url="https://example.org/f",
        resource_type="font",
        redirect_count=0,
        service_worker=object(),
    )
    with patch.object(engine.transport, "_browser_request") as network:
        sync = SimpleNamespace(request=req, abort=Mock())
        engine._broker(sync)
        sync.abort.assert_called_once_with("blockedbyclient")
        route = SimpleNamespace(
            request=req, abort_async=AsyncMock(), fulfill_async=AsyncMock()
        )
        asyncio.run(engine._broker(route))
        route.abort_async.assert_awaited_once()
        with patch("playwright.async_api.Route") as wrapper:
            wrapper.return_value.abort = AsyncMock()
            asyncio.run(
                engine._worker_route(SimpleNamespace(request=req, _impl_obj=object()))
            )
            wrapper.return_value.abort.assert_awaited_once_with("blockedbyclient")
        network.assert_not_called()
        assert engine._batch_filter.counts == {"font": 3}
    engine.close()


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
def test_filter_preserves_page_and_independent_batches(tmp_path):
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            table = {
                "/": (
                    "text/html",
                    b"""<style>@font-face{font-family:fixture;src:url(/face)}body{font-family:fixture, sans-serif}</style><body>Rendered text<img src="/picture"><script src="/script"></script></body>""",
                ),
                "/face": ("font/woff2", b"test-only"),
                "/picture": (
                    "image/svg+xml",
                    b'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><rect width="20" height="20" fill="red"/></svg>',
                ),
                "/script": (
                    "text/javascript",
                    b"document.body.style.background='lightblue'",
                ),
            }
            if self.path not in table:
                self.send_error(404)
                return
            mime, body = table[self.path]
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/"
        opts = {
            "policy": NetworkPolicy(allow_networks=("127.0.0.1/32",)),
            "viewport": (320, 160),
        }
        try:
            for folder, jobs, selection in [
                ("base", 2, None),
                ("light", 2, "font,tracker"),
                ("noimage", 1, "image"),
                ("again", 2, None),
            ]:
                hits.clear()
                flags = {"block_resources": selection} if selection else {}
                result = AeroBrowser.screenshot_batch(
                    [url] * jobs, tmp_path / folder, concurrency=jobs, **opts, **flags
                )
                assert result["success"]
                assert hits.count("/") == jobs and hits.count("/script") == jobs
                assert hits.count("/face") == (0 if folder == "light" else jobs)
                assert hits.count("/picture") == (0 if folder == "noimage" else jobs)
                if selection:
                    assert result["blocked"] == (
                        {"font": 2} if jobs == 2 else {"image": 1}
                    )
                else:
                    assert "blocked" not in result
                assert len(result["pages"]) == jobs
        finally:
            server.shutdown()
            thread.join(timeout=5)
    baseline = (tmp_path / "base/0001.png").read_bytes()
    assert baseline == (tmp_path / "again/0001.png").read_bytes()
    assert baseline != (tmp_path / "noimage/0001.png").read_bytes()


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
def test_filter_does_not_override_network_policy(site, tmp_path):
    with pytest.raises(AeroError) as exc:
        AeroBrowser.screenshot_batch(
            [site, site], tmp_path, concurrency=5, block_resources="media,font,tracker"
        )
    assert exc.value.code == "BLOCKED_DESTINATION"
    assert not list(tmp_path.iterdir())
