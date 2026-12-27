"""Owned HTML fixtures: identical rendered payloads delivered by server or script."""

import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parents[2]
TRUTH = ROOT / "tests/compatibility/ground_truth.json"
HELD_OUT = ROOT / "tests/compatibility/held_out.json"
CONTEXT = """This owned compatibility document describes an account with explicit
labels and public sample values. Its content is intentionally long enough to
distinguish a completed server response from an empty application mount point.
All links stay on controlled fixture servers."""
SECRETS = """<div hidden><a href='/hidden-secret'>HIDDEN_SECRET</a></div>
<span aria-hidden='true'>ARIA_SECRET</span><section inert>INERT_SECRET</section>
<input type='HIDDEN' aria-label='HIDDEN_INPUT_SECRET'>
<script>globalThis.scriptSentinel='SCRIPT_ONLY_SECRET'</script>
<template>TEMPLATE_SECRET</template>"""
SHADOW = """<h2>Shadow balance 73</h2><slot></slot>
<a href='/shadow-report'>Shadow report</a>
<button onclick="this.textContent='Shadow updated'">Shadow update</button>
<span hidden>HIDDEN_SECRET</span>"""
FRAGMENTS = {
    "same-frame": "<h1>Same origin frame</h1><iframe title='Local report' src='/frame'></iframe>",
    "cross-frame": "<h1>Cross origin frame</h1><iframe title='External report' src='{cross}/foreign'></iframe>",
    "shadow": "<h1>Shadow account</h1><div id='shadow-host'><span>Slotted account</span>{shadow}</div>",
    "forms": """<h1>Contact form</h1><form onsubmit="event.preventDefault();document.querySelector('#status').textContent='Form submitted'">
<label for='full-name'>Full name</label><input id='full-name' required>
<label>Choice<select><option value='a'>Alpha</option><option value='b'>Beta</option></select></label>
<label><input type='checkbox'>Accept terms</label>
<label><input type='radio' name='kind' value='p'>Personal</label>
<label><input type='radio' name='kind' value='b'>Business</label>
<button disabled>Disabled action</button><p>Required note</p><button>Send form</button><p id='status'></p></form>""",
    "tables": """<h1>Balance sheet</h1><table><thead><tr><th rowspan='2'>Account</th><th colspan='2' scope='colgroup'>Balance</th></tr>
<tr><th scope='col'>Debit</th><th scope='col'>Credit</th></tr></thead><tbody>
<tr><th scope='row'>Cash</th><td>42</td><td>0</td></tr>
<tr><th scope='row'>Bank</th><td>7<table><tr><th>Nested</th><td>9</td></tr></table></td><td>1</td></tr></tbody></table>""",
    "lazy": "<h1>Hydrated catalog</h1><section id='late'></section>",
    "routing": """<h1 id='route-title'>Route overview</h1><p id='route-body'>Account overview</p>
<a href='/details' onclick="event.preventDefault();history.pushState({},'',this.href);document.querySelector('#route-title').textContent='Route details';document.querySelector('#route-body').textContent='Account detail 95'">Open details</a>""",
}
LATE = "<p>Late balance 84</p><a href='/late-report'>Late report</a>"


def cases():
    return json.loads(TRUTH.read_text())["cases"]


def document(feature, rendering, cross):
    fragment = FRAGMENTS[feature].replace("{cross}", cross)
    shadow = f"<template shadowrootmode='open'>{SHADOW}</template>"
    fragment = fragment.replace("{shadow}", shadow if rendering == "ssr" else "")
    payload = f"<main>{fragment}<p>{CONTEXT}</p>{SECRETS}</main>"
    if rendering == "ssr":
        body, boot = payload, ""
    else:
        body = "<div id='app'></div>"
        boot = (
            "document.querySelector('#app').innerHTML="
            + json.dumps(payload).replace("<", "\\u003c")
            + ";"
        )
    if feature == "shadow" and rendering == "csr":
        boot += (
            "document.querySelector('#shadow-host').attachShadow({mode:'open'}).innerHTML="
            + json.dumps(SHADOW)
            + ";"
        )
    if feature == "lazy":
        boot += (
            "setTimeout(()=>{document.querySelector('#late').innerHTML="
            + json.dumps(LATE)
            + ";document.body.dataset.ready='true'},250);"
        )
    elif feature in {"same-frame", "cross-frame"}:
        boot += "const f=document.querySelector('iframe');if(f.contentDocument?.readyState==='complete'&&f.contentDocument.URL!=='about:blank')document.body.dataset.ready='true';else f.addEventListener('load',()=>document.body.dataset.ready='true');"
    else:
        boot += "document.body.dataset.ready='true';"
    return f"<!doctype html><html><head><title>Compatibility fixture</title></head><body>{body}<script>{boot}</script></body></html>"


@contextmanager
def fixture_servers(extra_pages=None):
    pages = extra_pages or {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path in pages:
                html = pages[self.path]
            elif self.path == "/frame":
                html = (
                    "<html><body><p>Frame balance 42</p><a href='/report'>Frame report</a>"
                    + SECRETS
                    + "</body></html>"
                )
            elif self.path == "/foreign":
                html = "<p>CROSS_ORIGIN_SECRET</p><a href='/cross-secret'>Cross secret link</a>"
            else:
                key = self.path.strip("/")
                try:
                    feature, rendering = key.rsplit("-", 1)
                    html = document(feature, rendering, cross)
                except (ValueError, KeyError):
                    self.send_error(404)
                    return
            raw = html.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    servers = [ThreadingHTTPServer(("127.0.0.1", 0), Handler) for _ in range(2)]
    cross = f"http://127.0.0.1:{servers[1].server_port}"
    threads = [Thread(target=s.serve_forever, daemon=True) for s in servers]
    for thread in threads:
        thread.start()
    try:
        yield f"http://127.0.0.1:{servers[0].server_port}"
    finally:
        for server, thread in zip(servers, threads):
            server.shutdown()
            server.server_close()
            thread.join()
