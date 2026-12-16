import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from aerobrowse.errors import AeroError
from aerobrowse.security import NetworkPolicy, SafeTransport
from experiments.engine_spike.runtime import ExperimentalBrowser, Runtime


@contextmanager
def origin():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.2/forbidden")
                self.end_headers()
                return
            body = b"<html><body><p>Network reached</p></body></html>"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_default_navigation_and_page_fetch_cannot_reach_loopback():
    with origin() as (base, requests), ExperimentalBrowser() as browser:
        with pytest.raises(AeroError) as failure:
            browser.fetch(base)
        assert failure.value.code == "BLOCKED_DESTINATION"
        with Runtime("<html><body></body></html>", base) as runtime:
            runtime.execute(
                "globalThis.outcome=null;fetch("
                + json.dumps(base)
                + ").catch(e=>outcome=String(e))"
            )
            runtime.drain()
            assert "BLOCKED_DESTINATION" in runtime.execute("outcome")
        assert requests == []


def test_owned_fetch_occurs_and_redirect_is_revalidated():
    with origin() as (base, requests):
        transport = SafeTransport(NetworkPolicy(allow_networks=("127.0.0.1/32",)))
        try:
            with Runtime("<html><body></body></html>", base, transport) as runtime:
                runtime.execute(
                    'fetch("/ok").then(r=>r.text()).then(t=>document.body.textContent=t)'
                )
                runtime.drain()
                assert "Network reached" in runtime.serialize()
                runtime.execute(
                    'globalThis.blocked=null;fetch("/redirect").catch(e=>blocked=String(e))'
                )
                runtime.drain()
                assert "BLOCKED_DESTINATION" in runtime.execute("blocked")
            assert requests == ["/ok", "/redirect"]
        finally:
            transport.close()
