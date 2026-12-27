"""Three alternating rounds. Run with the project Python and two checkout paths."""

import hashlib
import json
import os
import ssl
import subprocess
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

HTML = (
    "<title>Balances</title><main><h1>Account</h1>"
    + "<p>Statement नमस्ते 世界</p>" * 40
    + "<button>Print</button><p hidden>WITHHELD</p></main>"
).encode()


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(HTML)))
        self.end_headers()
        self.wfile.write(HTML)

    def log_message(self, *args):
        pass


WORK = """
import time,sys
clock = time.perf_counter_ns
entry = clock()
import json,ssl
from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy, SafeTransport, _PinnedConnection
from aerobrowse.tokens import encoding
loaded = clock()
url, mode, start = sys.argv[1:]
marks = {}
def watch(cls, name, label):
    old = getattr(cls,name)
    def timed(*args,**kwargs):
        begin = clock()
        result = old(*args, **kwargs)
        marks[label] = (clock()-begin)/1e6
        return result
    setattr(cls,name,timed)
if mode=='profile':
    watch(SafeTransport,'_https_context','context')
    watch(_PinnedConnection,'connect','connect')
    watch(AeroBrowser,'_remember','envelope')
    from aerobrowse.pruner import SemanticPruner
    watch(SemanticPruner,'_prune','prune')
    pre = clock()
    encoding('cl100k_base')
    marks['tokenizer']=(clock()-pre)/1e6
with AeroBrowser('turbo',policy=NetworkPolicy(allow_networks=('127.0.0.1/32',))) as browser:
    result=browser.fetch(url)
    received=clock()
    assert result['success'] and 'WITHHELD' not in str(result) and result['engine']=='turbo',result.get('error')
    assert 'playwright' not in sys.modules
    ctx=browser.turbo.transport._https_context() if mode=='cold' else browser.turbo.transport._tls_context
    if ctx is None:
        ctx=browser.turbo.transport._https_context()
    assert ctx.verify_mode==ssl.CERT_REQUIRED and ctx.check_hostname
    next_transport=SafeTransport(browser.policy)
    t=clock()
    second=next_transport._https_context()
    second_ms=(clock()-t)/1e6
    assert second.verify_mode==ssl.CERT_REQUIRED and second.check_hostname
    next_transport.close()
    data={'interpreter':(entry-int(start))/1e6,'imports':(loaded-entry)/1e6,'total':(received-int(start))/1e6,'shared':second is ctx,'second_context':second_ms,'marks':marks,'result':result}
    print(json.dumps(data))
"""
MCP = """
import time,asyncio,json,sys
from aerobrowse.mcp_server import lifespan,mcp
from aerobrowse.tokens import finish_response, encoding
async def probe():
    start=time.perf_counter_ns()
    async with lifespan(mcp):
        entered=time.perf_counter_ns()
        await asyncio.sleep(0.5)
        ready=encoding.cache_info().currsize
        begin=time.perf_counter_ns()
        page=finish_response({'success':True,'markdown':'Statement नमस्ते 世界'},'request','session')
        elapsed=(time.perf_counter_ns()-begin)/1e6
        assert page['success'] and 'playwright' not in sys.modules
        print(json.dumps({'ready':ready,'lifespan_entry':(entered-start)/1e6,'first_envelope':elapsed, 'tokens':page['serialized_output']['tokens']}))
asyncio.run(probe())
"""


def run(linux, mounted, out):
    with (
        tempfile.TemporaryDirectory() as td,
        ThreadingHTTPServer(("127.0.0.1", 0), Site) as server,
        out.open("x") as stream,
    ):
        key, crt, trust = (Path(td) / n for n in ("key.pem", "cert.pem", "trust.pem"))
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-nodes",
                "-newkey",
                "rsa:2048",
                "-days",
                "1",
                "-subj",
                "/CN=Owned",
                "-addext",
                "subjectAltName=IP:127.0.0.1",
                "-keyout",
                str(key),
                "-out",
                str(crt),
            ],
            check=True,
            stderr=subprocess.PIPE,
        )
        trust.write_bytes(
            Path(ssl.get_default_verify_paths().cafile).read_bytes()
            + b"\n"
            + crt.read_bytes()
        )
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(crt, key)
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"https://127.0.0.1:{server.server_port}/"
            for i in range(3):
                pair = [("linux", linux), ("mounted", mounted)]
                for fs, path in pair if i % 2 == 0 else pair[::-1]:
                    env = {
                        **os.environ,
                        "SSL_CERT_FILE": str(trust),
                        "PYTHONPATH": str(path),
                    }
                    for mode in ["cold", "profile", "mcp"]:
                        cmd = [
                            sys.executable,
                            "-c",
                            MCP if mode == "mcp" else WORK,
                            url,
                            mode,
                        ]
                        proc = subprocess.run(
                            [*cmd, str(time.perf_counter_ns())],
                            cwd=td,
                            env=env,
                            stdout=subprocess.PIPE,
                            timeout=90,
                            check=True,
                        )
                        data = json.loads(proc.stdout)
                        row = {
                            "round": i + 1,
                            "fs": fs,
                            "mode": mode,
                            "python": sys.version.split()[0],
                            "html": hashlib.sha256(HTML).hexdigest(),
                            **data,
                        }
                        print(
                            json.dumps(row, ensure_ascii=False), file=stream, flush=True
                        )
                        print(
                            i + 1,
                            fs,
                            mode,
                            {k: v for k, v in data.items() if k != "result"},
                            flush=True,
                        )
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
