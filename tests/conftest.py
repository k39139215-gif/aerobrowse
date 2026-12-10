import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest


class _OfflineEncoding:
    """Deterministic test double; never used by the installed application."""

    def encode(self, text: str, disallowed_special: tuple = ()) -> list[str]:
        del disallowed_special
        return re.findall(r"\w+|[^\w\s]", text, flags=re.UNICODE)


@pytest.fixture(autouse=True)
def offline_tokenizer(monkeypatch, request):
    """Keep ordinary unit tests independent of tiktoken's first-run data download."""
    if request.node.get_closest_marker("live_tokenizer"):
        return
    import aerobrowse.tokens as token_module

    monkeypatch.setattr(token_module, "encoding", lambda name: _OfflineEncoding())


@pytest.fixture
def site():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/loop":
                self.send_response(302)
                self.send_header("Location", "/loop")
                self.end_headers()
                return
            if self.path == "/slow":
                import time

                time.sleep(0.2)
                self.send_response(200)
                self.end_headers()
                return
            if self.path == "/form":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b"""<html><head><title>Form fixture</title></head><body><label>Name<input name=name></label><label>Choice<select><option value=a>A</option><option value=b>B</option></select></label><label>Agree<input type=checkbox></label><button onclick="document.querySelector('p').textContent='Changed by JavaScript'">Update</button><p>Original</p></body></html>"""
                )
                return
            if self.path == "/set-http-cookie":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header(
                    "Set-Cookie",
                    "aero_http_session=authenticated; HttpOnly; Path=/; SameSite=Lax",
                )
                self.send_header("Set-Cookie", "aero_scope=private; HttpOnly; Path=/")
                self.end_headers()
                self.wfile.write(
                    b"<html><body><h1>HTTP session established</h1>"
                    b"<script>document.cookie='js_session=client; Path=/';</script>"
                    b"</body></html>"
                )
                return
            if self.path == "/whoami-http":
                cookie = self.headers.get("Cookie", "")
                authenticated = (
                    "aero_http_session=authenticated" in cookie
                    and "aero_scope=private" in cookie
                    and "js_session=client" in cookie
                )
                body = b"authenticated" if authenticated else b"anonymous"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"<html><body>" + body + b"</body></html>")
                return
            if self.path == "/set-cookie":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b"""<html><body><script>document.cookie='aero_session=authenticated; path=/; SameSite=Lax';</script><h1>Session cookie set</h1></body></html>"""
                )
                return
            if self.path == "/whoami":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b"""<html><body><script>document.body.textContent=document.cookie.includes('aero_session=authenticated')?'authenticated':'anonymous';</script></body></html>"""
                )
                return
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<h1>Private service secret</h1>")

        def log_message(self, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()
    thread.join()
