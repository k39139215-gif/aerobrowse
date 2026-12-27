"""Compare direct Turbo fetches in fresh processes with identical loopback HTML."""
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

HTML = ('<main><h1>Inventory</h1>' + ''.join(
    f'<button aria-label="Add product {i}">Add {i}</button>' for i in range(400)
) + '<button hidden>Private</button></main>').encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Content-Length', str(len(HTML)))
        self.end_headers()
        self.wfile.write(HTML)

    def log_message(self, *args):
        pass


def sample(root, url):
    sys.path.insert(0, str(root))
    from aerobrowse import tokens
    from aerobrowse.engine import AeroBrowser
    from aerobrowse.security import NetworkPolicy

    assert Path(tokens.__file__).resolve().parent == root / 'aerobrowse'
    counts = Counter()
    original_encoding, version = tokens.encoding, tokens.version

    class Tracked:
        def encode(self, text, **kwargs):
            counts['encodes'] += 1
            return original_encoding('cl100k_base').encode(text, **kwargs)

    def tracked_version(name):
        counts['lookups'] += 1
        return version(name)

    with AeroBrowser(default_mode='turbo', policy=NetworkPolicy(allow_networks=('127.0.0.1/32',))) as browser:
        times = []
        stable = set()
        for i in range(13):
            if i == 12:  # Isolate instrumentation from timed requests.
                tokens.encoding = lambda name: Tracked()
                tokens.version = tracked_version
            start = time.perf_counter_ns()
            page = browser.fetch(url)
            elapsed = (time.perf_counter_ns() - start) / 1e6
            if i < 12:
                times.append(elapsed)
            assert page['success'] and len(page['actions']) == 400 and 'Private' not in str(page)
            metric = page.pop('serialized_output')
            serialized = json.dumps(page, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
            assert metric['tokens'] == len(original_encoding('cl100k_base').encode(serialized, disallowed_special=()))
            assert metric['bytes'] == len(serialized.encode())
            for key in ('elapsed_ms', 'session_id', 'url'):
                page.pop(key)
            stable.add(hashlib.sha256(json.dumps(page, sort_keys=True).encode()).hexdigest())
        assert len(stable) == 1
        print(json.dumps(dict(imported=tokens.__file__, cwd=os.getcwd(), warmup=times[0], samples_ms=times[1:],
                              median_ms=statistics.median(times[1:]), encodes=counts['encodes'], lookups=counts['lookups'],
                              stable_sha256=stable.pop(), tokenizer=page['tokenizer'])))


def benchmark(out):
    repo = Path.cwd()
    sys.path.insert(0, str(repo))
    from benchmarks.head_to_head.scoring import compare

    rows = []
    with tempfile.TemporaryDirectory() as neutral, HTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}/'
            for n in range(3):
                for name in (['before', 'after'] if n != 1 else ['after', 'before']):
                    root = out / 'before' if name == 'before' else repo
                    freeze = repo / 'evidence/head-to-head/freeze.json' if name == 'before' else out / 'freeze.json'
                    manifest = json.loads(freeze.read_bytes())
                    for path, digest in manifest['files'].items():
                        if path.startswith('aerobrowse/'):
                            assert hashlib.sha256((root / path).read_bytes()).hexdigest() == digest, path
                    command = [sys.executable, '-I', str(Path(__file__).resolve()), str(root), url]
                    row = json.loads(subprocess.check_output(command, cwd=neutral, timeout=120))
                    rows.append(dict(round=n+1, mode=name, commit=manifest['commit'], **row))
                    print(n+1, name, row['median_ms'], row['encodes'], row['lookups'], flush=True)
        finally:
            server.shutdown()
            thread.join()
    assert len({r['stable_sha256'] for r in rows}) == 1
    before, after = ([r['median_ms'] for r in rows if r['mode'] == k] for k in ('before','after'))
    report = dict(rows=rows, python=sys.version, executable=sys.executable, platform=platform.platform(),
                  html_sha256=hashlib.sha256(HTML).hexdigest(), bytes=len(HTML), actions=400,
                  before_ms=statistics.median(before), after_ms=statistics.median(after), verdict=compare(after,before))
    with (out / 'tokens.json').open('x') as stream:
        json.dump(report, stream, indent=2)
    print(report['verdict'])


if len(sys.argv) == 3:
    sample(Path(sys.argv[1]), sys.argv[2])
else:
    benchmark(Path(sys.argv[1]).resolve())
