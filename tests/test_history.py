"""Session navigation history regression tests."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy

pytestmark = pytest.mark.browser


@pytest.fixture
def history_site():
    pages = {
        "/a": "<html><body><h1>History A</h1></body></html>",
        "/b": "<html><body><h1>History B</h1></body></html>",
        "/c": "<html><body><h1>History C</h1></body></html>",
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = pages.get(
                self.path, "<html><body><h1>Unknown history page</h1></body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    thread.join(timeout=2)
    server.server_close()


def test_back_forward_and_forward_branch_truncation(history_site):
    browser = AeroBrowser(
        default_mode="fidelity",
        policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
    )
    try:
        first = browser.fetch(history_site + "/a", force_fidelity=True)
        second = browser.fetch(history_site + "/b", force_fidelity=True)
        assert first["success"] and "History A" in first["markdown"]
        assert second["success"] and "History B" in second["markdown"]

        back = browser.back()
        assert back["success"] and "History A" in back["markdown"]
        forward = browser.forward()
        assert forward["success"] and "History B" in forward["markdown"]

        browser.back()
        branch = browser.fetch(history_site + "/c", force_fidelity=True)
        assert branch["success"] and "History C" in branch["markdown"]
        no_forward = browser.forward()
        assert no_forward["error"]["code"] == "NO_FORWARD_HISTORY"

        back_to_start = browser.back()
        assert back_to_start["success"] and "History A" in back_to_start["markdown"]
        forward_to_branch = browser.forward()
        assert (
            forward_to_branch["success"]
            and "History C" in forward_to_branch["markdown"]
        )
    finally:
        browser.close()


def test_history_boundary_errors(history_site):
    browser = AeroBrowser(
        default_mode="fidelity",
        policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
    )
    try:
        assert browser.back()["error"]["code"] == "NO_HISTORY"
        assert browser.forward()["error"]["code"] == "NO_FORWARD_HISTORY"
        page = browser.fetch(history_site + "/a", force_fidelity=True)
        assert page["success"]
        assert browser.back()["error"]["code"] == "NO_HISTORY"
    finally:
        browser.close()
