"""Score the first navigation, before a subsequent live snapshot can hide a miss."""

import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import cases, fixture_servers
from benchmarks.compatibility.metrics import score

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(sys.platform != "linux", reason="isolated Chromium"),
]


def auto():
    return AeroBrowser(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))


@pytest.mark.parametrize(
    "case",
    [c for c in cases() if c.get("feature") in {"same-frame", "cross-frame"}],
    ids=lambda c: c["id"],
)
def test_first_auto_frame_response(case):
    with fixture_servers() as base, auto() as browser:
        first = browser.fetch(base + "/" + case["id"])
        assert first["success"], first
        metrics = score(case, first, base)
        assert not metrics["missing_strings"], metrics
        assert not metrics["leaked_strings"], metrics
        assert not metrics["missing_actions"], metrics
        assert not metrics["extra_actions"], metrics
        if case["rendering"] == "ssr":
            assert first["fallback_reason"] == "iframe"
        else:
            assert first["fallback_reason"] == "dynamic_content"
        # The next navigation stays on the same live tab.
        again = browser.fetch(base + "/" + case["id"])
        assert again["success"]
        assert again["tab_id"] == first["tab_id"]
        assert "fallback_reason" not in again
        assert again["markdown"] == first["markdown"]


def test_nested_frame_waits_for_delayed_child_and_keeps_live_action():
    class Pages(dict):
        def __getitem__(self, path):
            if path == "/leaf":
                time.sleep(0.15)
            return super().__getitem__(path)

    pages = Pages(
        {
            "/outer": "<h1>Overview</h1><iframe src='/inner'></iframe>",
            "/inner": "<p>Account</p><iframe src='/leaf'></iframe>",
            "/leaf": """<button onclick="this.textContent='Done'">Save</button>
                <p hidden>Hidden child</p>""",
        }
    )
    with fixture_servers(pages) as base, auto() as browser:
        first = browser.fetch(base + "/outer")
        assert first["success"], first
        assert "Account" in first["markdown"], first
        assert "Hidden child" not in str(first)
        (action,) = first["actions"]
        assert action["label"] == "Save"
        assert action["executable"]
        clicked = browser.click(action["id"], first["generation"])
        assert clicked["success"], clicked
        assert "Done" in clicked["markdown"], clicked


def test_inline_and_sandboxed_frames_respect_browser_origin():
    html = """<iframe srcdoc="<p>Public inline</p><button>Inspect</button>"></iframe>
        <iframe sandbox title="Private" srcdoc="<p>Private inline</p>"></iframe>
        <iframe hidden srcdoc="<p>Hidden inline</p>"></iframe>"""
    with fixture_servers({"/inline": html}) as base, auto() as browser:
        first = browser.fetch(base + "/inline")
        assert first["success"], first
        assert "Public inline" in first["markdown"], first
        assert "Embedded content inaccessible: Private" in first["markdown"]
        assert "Private inline" not in str(first)
        assert "Hidden inline" not in str(first)
        (action,) = first["actions"]
        assert browser.click(action["id"], first["generation"])["success"]


def test_removed_and_empty_frames_leave_no_stale_content():
    pages = {
        "/outer": """<h1>Overview</h1><iframe src='/frame'></iframe>
            <script>document.querySelector('iframe').remove()</script>
            <iframe src='/empty'></iframe>""",
        "/empty": "<html><body></body></html>",
    }
    with fixture_servers(pages) as base, auto() as browser:
        first = browser.fetch(base + "/outer")
        assert first["success"], first
        assert "Overview" in first["markdown"], first
        assert "Frame balance" not in str(first)
        assert not first["actions"]
        assert not first["quality"]["embedded_content_inaccessible"]


def test_child_redirects_follow_browser_origin_and_broker_policy():
    class Redirects(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path in destinations:
                self.send_response(302)
                self.send_header("Location", destinations[self.path])
                self.end_headers()
                return
            body = (
                "<p>Child receipt</p>"
                if self.path == "/receipt"
                else f"<iframe title='Report' src='/jump{self.path}'></iframe>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body.encode())

    with (
        fixture_servers() as foreign,
        ThreadingHTTPServer(("127.0.0.1", 0), Redirects) as server,
        auto() as browser,
    ):
        base = f"http://127.0.0.1:{server.server_port}"
        destinations = {
            "/jump/local": "/receipt",
            "/jump/foreign": foreign + "/foreign",
            "/jump/denied": "http://127.0.0.2/denied",
        }
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            first = browser.fetch(base + "/local")
            assert first["success"], first
            assert "Child receipt" in first["markdown"], first
            cross = browser.fetch(base + "/foreign")
            assert cross["success"], cross
            assert "Embedded content inaccessible: Report" in cross["markdown"]
            assert "CROSS_ORIGIN_SECRET" not in str(cross)
            denied = browser.fetch(base + "/denied")
            assert not denied["success"], denied
            assert not denied["markdown"], denied
            assert denied["error"]["code"] == "BLOCKED_DESTINATION"
            assert browser.fetch(base + "/local")["success"]
        finally:
            server.shutdown()
            thread.join()


def test_unresolved_child_has_one_deadline_and_no_partial_snapshot():
    class Pages(dict):
        def __getitem__(self, path):
            if path == "/slow":
                time.sleep(1.5)
            return super().__getitem__(path)

    pages = Pages(
        {
            "/outer": "<p>Parent</p><iframe src='/slow'></iframe>",
            "/slow": "<p>Eventually</p>",
            "/ready": "<p>Ready</p>",
        }
    )
    with fixture_servers(pages) as base, auto() as browser:
        assert browser.fetch(base + "/ready", force_fidelity=True)["success"]
        first = browser.fetch(base + "/outer")
        assert not first["success"], first
        assert first["error"]["code"] == "FRAME_TIMEOUT", first
        assert not first["markdown"]
        assert not first["actions"]
        assert not browser.snapshot()["success"]
        assert browser.fetch(base + "/ready")["success"]
