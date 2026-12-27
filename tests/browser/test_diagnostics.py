import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from aerobrowse import AeroBrowser
from aerobrowse.runtime import ResourceLimits
from aerobrowse.security import NetworkPolicy

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(
        sys.platform != "linux", reason="requires isolated Linux Chromium"
    ),
]


@pytest.fixture
def diagnostic_site():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/api"):
                self.send_response(418)
                body = b"response body must not appear in diagnostics"
                content_type = "text/plain"
            else:
                self.send_response(200)
                body = b"""<!doctype html><html><body>
                <button onclick="this.textContent='Clicked'">Ready</button>
                <script>console.info('document log')</script>
                </body></html>"""
                content_type = "text/html"
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def browser_options():
    return {
        "default_mode": "fidelity",
        "policy": NetworkPolicy(allow_networks=("127.0.0.1/32",)),
        "resource_limits": ResourceLimits(processes=256),
    }


def test_diagnostics_capture_completed_and_failed_requests_without_staling_actions(
    diagnostic_site,
):
    with AeroBrowser(**browser_options()) as browser:
        assert browser.fetch(diagnostic_site + "/?initial=secret")["success"]
        assert browser.evaluate("""(()=>{
            console.warn('warning message'); console.error('error message');
            Promise.allSettled([
                fetch('/api?token=private#secret').then(response => response.text()),
                fetch('http://127.0.0.2:12345/blocked?token=private')
            ]).then(()=>{
                console.log('requests finished');
                document.querySelector('button').textContent='Done';
            });
            return true;
        })()""")["success"]
        ready = browser.wait(name="Done", role="button")
        assert ready["success"], ready
        records = browser.network_requests()
        assert records["success"], records
        assert any(
            request["url"] == diagnostic_site + "/api"
            for request in records["requests"]
        ), records
        api = next(
            request
            for request in records["requests"]
            if request["url"] == diagnostic_site + "/api"
        )
        assert api["status"] == 418 and api["outcome"] == "complete", records
        failed = next(
            request for request in records["requests"] if "/blocked" in request["url"]
        )
        assert failed["status"] is None and failed["outcome"] == "failed", records
        assert all(
            "?" not in request["url"] and "#" not in request["url"]
            for request in records["requests"]
        )
        messages = browser.console_messages()
        assert messages["success"], messages
        assert {"type": "warning", "message": "warning message"} in messages["messages"]
        assert {"type": "error", "message": "error message"} in messages["messages"]
        button = next(
            action for action in ready["actions"] if action["accessible_name"] == "Done"
        )
        assert browser.click(button["id"], ready["generation"])["success"]
        assert "Clicked" in browser.snapshot()["markdown"]


def test_diagnostics_are_bounded_reset_on_documents_and_isolated_by_tab(
    diagnostic_site,
):
    with AeroBrowser(**browser_options()) as browser:
        first = browser.fetch(diagnostic_site + "/first")
        assert first["success"], first
        first_tab = first["tab_id"]
        assert browser.evaluate(
            "(()=>{for(let i=0;i<300;i++) console.log('entry-'+i); return true})()"
        )["success"]
        console = browser.console_messages(100)
        assert console["success"], console
        assert console["dropped"] >= 44 and console["truncated"]
        assert len(console["messages"]) == 100
        assert console["messages"][-1]["message"] == "entry-299"
        assert browser.evaluate(
            "(()=>{history.pushState({},'', '#same-document'); return true})()"
        )["success"]
        assert browser.console_messages(1)["messages"][-1]["message"] == "entry-299"
        second = browser.new_tab(diagnostic_site + "/second")
        assert second["success"], second
        assert browser.console_messages()["messages"] == [
            {"type": "info", "message": "document log"}
        ]
        assert browser.evaluate("(()=>{console.log('second tab'); return true})()")[
            "success"
        ]
        assert browser.switch_tab(first_tab)["success"]
        assert browser.console_messages(1)["messages"][-1]["message"] == "entry-299"
        assert browser.reload()["success"]
        assert browser.console_messages()["messages"] == [
            {"type": "info", "message": "document log"}
        ]
        assert browser.console_messages()["dropped"] == 0
        assert browser.close_tab(second["tab_id"])["success"]
        assert browser.fetch(diagnostic_site + "/third")["success"]
        records = browser.network_requests()
        assert records["success"] and records["dropped"] == 0, records
        assert all("/first" not in request["url"] for request in records["requests"])
        assert browser.evaluate("(()=>{console.log('third document'); return true})()")[
            "success"
        ]
        assert browser.back()["success"]
        # A BFCache restore commits a document without rerunning its scripts.
        restored = browser.console_messages()
        assert restored["success"] and restored["dropped"] == 0, restored
        assert all(
            message["message"] != "third document" for message in restored["messages"]
        )
    with AeroBrowser(**browser_options()) as other:
        assert other.fetch(diagnostic_site)["success"]
        assert other.console_messages()["messages"] == [
            {"type": "info", "message": "document log"}
        ]
