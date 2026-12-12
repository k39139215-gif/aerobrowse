"""Portable state and files through the normal SDK and quota-controlled worker."""

import base64
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from aerobrowse import AeroBrowser
from aerobrowse.security import NetworkPolicy


@pytest.mark.browser
def test_sdk_portable_state_and_file_bytes():
    payload = bytes(range(256)) * 8192

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header(
                "Content-Type",
                "application/octet-stream" if self.path == "/file" else "text/html",
            )
            self.end_headers()
            self.wfile.write(
                payload
                if self.path == "/file"
                else b'<h1>SDK fixture</h1><label>File<input type="file"></label>'
            )

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    try:
        with AeroBrowser(
            default_mode="fidelity",
            policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
        ) as browser:
            page = browser.fetch(origin)
            assert page["success"], page
            assert browser.storage(action="set", key="key", value="sdk-secret")[
                "success"
            ]
            assert browser.cookies(action="set", name="sdk", value="cookie-secret")[
                "success"
            ]
            state = browser.session_state()["state"]
            state["local"]["large"] = ""
            remaining = 2 * 1024 * 1024 - len(
                json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode()
            )
            state["local"]["large"] = "é" * (remaining // 2) + "x" * (remaining % 2)
            assert browser.session_state("import", state)["success"]
            assert browser.session_state()["state"] == state
            action = next(
                a for a in browser.snapshot()["actions"] if a["input_type"] == "file"
            )
            uploaded = browser.upload(
                action["id"], "sdk.bin", base64.b64encode(payload).decode()
            )
            assert uploaded["success"], uploaded
            downloaded = browser.download(origin + "/file")
            assert downloaded["success"], downloaded
            assert base64.b64decode(downloaded["data"]) == payload
        with AeroBrowser(
            default_mode="fidelity",
            policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
        ) as browser:
            assert browser.fetch(origin)["success"]
            assert browser.session_state()["state"]["local"] == {}
            restored = browser.session_state("import", state)
            assert restored["success"], restored
            assert browser.session_state()["state"] == state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
