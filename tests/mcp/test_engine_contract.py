"""Check destination policy and extraction against the real native binary."""

import json
import os
import subprocess
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from aerobrowse import TurboEngine
from aerobrowse.security import NetworkPolicy
from aerobrowse.turbo import RustTurboWorker, _rust_result

BLOCKED = [
    "http://127.0.0.1",
    "http://10.1.1.1",
    "http://172.16.1.1",
    "http://192.168.1.1",
    "http://169.254.169.254",
    "http://[::1]",
    "http://[fc00::1]",
    "http://[fe80::1]",
    "http://[::ffff:127.0.0.1]",
    "http://0.0.0.0",
    "http://224.0.0.1",
    "http://localhost",
    "http://svc.internal",
    "file:///etc/passwd",
    "javascript:alert(1)",
    "data:text/html,x",
    "http://user:secret@example.com",
]


@pytest.mark.native_contract
@pytest.mark.usefixtures("python_turbo")
@pytest.mark.parametrize("url", BLOCKED)
def test_both_native_and_python_reject_destination(url):
    binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
    if not binary:
        pytest.skip(
            "native_contract requires AEROBROWSE_NATIVE_BINARY; run in Rust CI job"
        )
    native = subprocess.run(
        [binary, "fetch", url], capture_output=True, text=True, timeout=20, check=False
    )
    assert native.returncode != 0
    response = json.loads(native.stdout)
    assert response["success"] is False
    assert response["error"]["code"].split(":", 1)[0] in {
        "BLOCKED_DESTINATION",
        "INVALID_URL",
    }
    with closing(TurboEngine()) as engine:
        assert engine.backend == "python"
        python = engine.fetch(url)
    assert python["success"] is False
    assert python["error"]["code"] in {"BLOCKED_DESTINATION", "INVALID_URL"}


@pytest.mark.native_contract
def test_native_browser_cannot_silently_fall_back_to_unrestricted_runtime():
    binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
    if not binary:
        pytest.skip(
            "native_contract requires AEROBROWSE_NATIVE_BINARY; run in Rust CI job"
        )
    result = subprocess.run(
        [binary, "fetch", "https://example.com", "--fidelity"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode != 0
    assert json.loads(result.stdout)["error"]["code"].startswith(
        "NETWORK_ISOLATION_UNAVAILABLE"
    )


@pytest.fixture(scope="module")
def extraction_site():
    pages = {
        "/list": "<ul><li><span><a href='read'>Read...</a></span> <button>Go</button></li></ul>",
        "/nested": "<ol start='4' reversed><li>Outer<ul><li><a href='read'>Read...</a> <button>Go</button></li></ul></li><li value='9'>Nine</li><li>Eight</li></ol>",
        "/div": "<div><a href='read'>Read...</a> <button>Go</button></div>",
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            text = pages.get(self.path)
            if text is not None:
                text = "<base href='/docs/'><base href='/ignored/'>" + text
            else:
                text = "<p>Café €10</p>"
            charset = self.path[1:] if self.path not in pages else "UTF-8"
            encoding = (
                "cp1252" if charset in ("windows-1252", "iso-8859-1") else "utf-8"
            )
            if charset == "windows-1251":
                text, encoding = "<p>Привет, мир! €10</p>", "cp1251"
            body = text.encode(encoding)
            if self.path == "/malformed":
                charset, body = "utf-8", b"<p>before \xff after</p>"
            if self.path == "/bom":
                charset, body = "windows-1251", b"\xef\xbb\xbf" + body
            self.send_response(200)
            self.send_header("Content-Type", f'text/html; Charset="{charset}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(5)


@pytest.mark.native_contract
@pytest.mark.usefixtures("python_turbo")
@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("list", "- [Read...]({href}) Go"),
        ("nested", "4. Outer\n  - [Read...]({href}) Go\n9. Nine\n8. Eight"),
        ("div", "[Read...]({href}) Go"),
        ("windows-1251", "Привет, мир! €10"),
        ("malformed", "before � after"),
        ("bom", "Café €10"),
        ("windows-1252", "Café €10"),
        ("iso-8859-1", "Café €10"),
        ("utf-8", "Café €10"),
        ("unknown-charset", "Café €10"),
    ],
)
def test_turbo_extraction_parity(extraction_site, path, expected, monkeypatch):
    binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
    if not binary:
        pytest.skip("native_contract requires AEROBROWSE_NATIVE_BINARY")
    monkeypatch.delenv("AEROBROWSE_EXPERIMENTAL_NATIVE_TURBO", raising=False)
    url = f"{extraction_site}/{path}"
    href = f"{extraction_site}/docs/read"
    networks = ("127.0.0.1/32",)
    with (
        closing(TurboEngine(policy=NetworkPolicy(allow_networks=networks))) as python,
        closing(RustTurboWorker(binary, networks)) as rust,
    ):
        assert python.backend == "python"
        pages = [python.fetch(url), _rust_result(rust.fetch(url))]
    cli = subprocess.run(
        [binary, "markdown", url],
        env={**os.environ, "AEROBROWSE_ALLOW_NETWORKS": networks[0]},
        capture_output=True,
        check=True,
        timeout=15,
    )
    assert cli.stdout.decode() == expected.format(href=href)
    for page in pages:
        assert page["success"] and page["url"] == url
        assert page["markdown"] == cli.stdout.decode()
        actions = [
            (a["tag"], a["label"], a["href"], a["executable"]) for a in page["actions"]
        ]
        assert actions == (
            [("a", "Read...", href, False), ("button", "Go", "", False)]
            if "{href}" in expected
            else []
        )
