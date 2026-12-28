"""Exercise Turbo page admission without changing binary download behavior."""

import os
import subprocess
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from aerobrowse.security import NetworkPolicy, SafeTransport
from aerobrowse.turbo import RustTurboWorker, TurboEngine

LOCAL = ("127.0.0.1/32",)
REJECT = {
    "pdf": ("Application/PDF; version=1.7", b"%PDF-1.7 fake"),
    "image": ("image/png", b"PNG"),
    "opaque": ("application/octet-stream", b"bytes"),
    "no-type": (None, b"%PDF-1.7 fake"),
    "mislabelled": ("text/html", b"%PDF-1.7 fake"),
    "binary": (None, b"file\x00data"),
    "binary-text": ("text/plain", b"file\x00data"),
}
ACCEPT = {
    "html": ("application/xhtml+xml", b"<p>Text</p>"),
    "plain": ("text/plain; charset=utf-8", b"Text"),
    "wide": ("text/html; charset=utf-16le", "<p>Text</p>".encode("utf-16le")),
    "json": ("application/json", b'{"title":"Text"}'),
    "vendor": ("application/feed+json", b'{"title":"Text"}'),
    "untyped": (None, b"<p>Text</p>"),
}


@pytest.fixture(scope="module")
def documents():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            kind, data = (REJECT | ACCEPT)[self.path[1:]]
            self.send_response(200)
            if kind:
                self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            thread.join(5)


@pytest.mark.usefixtures("python_turbo")
@pytest.mark.parametrize("path", [*REJECT, *ACCEPT])
def test_turbo_returns_only_text_pages(documents, path, monkeypatch):
    monkeypatch.delenv("AEROBROWSE_EXPERIMENTAL_NATIVE_TURBO", raising=False)
    with closing(TurboEngine(policy=NetworkPolicy(allow_networks=LOCAL))) as engine:
        assert engine.backend == "python"
        result = engine.fetch(documents + path)
    if path in ACCEPT:
        assert result["success"] and "Text" in result["markdown"]
    else:
        assert (
            not result["success"] and not result["markdown"] and not result["actions"]
        )
        assert result["error"]["code"] == "UNSUPPORTED_CONTENT_TYPE"


def test_raw_transport_still_accepts_binary_downloads(documents):
    with closing(SafeTransport(NetworkPolicy(allow_networks=LOCAL))) as transport:
        assert transport.request(documents + "pdf").body == b"%PDF-1.7 fake"


@pytest.mark.native_contract
def test_rust_session_and_markdown_reject_binary_then_accept_text(documents):
    binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
    if not binary:
        pytest.skip("native_contract requires AEROBROWSE_NATIVE_BINARY")
    with closing(RustTurboWorker(binary, LOCAL)) as rust:
        for path in (*REJECT, *ACCEPT):
            url = documents + path
            result = rust.fetch(url)
            cli = subprocess.run(
                [binary, "markdown", url],
                env={**os.environ, "AEROBROWSE_ALLOW_NETWORKS": LOCAL[0]},
                capture_output=True,
                check=False,
                timeout=15,
            )
            if path in ACCEPT:
                assert (
                    result["success"]
                    and "Text" in result["result"]["pruned"]["markdown"]
                )
                assert cli.returncode == 0 and b"Text" in cli.stdout
            else:
                assert not result["success"]
                assert result["error"]["code"] == "UNSUPPORTED_CONTENT_TYPE"
                assert cli.returncode == 1 and not cli.stdout
                assert cli.stderr.strip() == b"UNSUPPORTED_CONTENT_TYPE"
