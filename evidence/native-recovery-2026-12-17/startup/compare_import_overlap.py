"""Measure the engine import change around exact static fetches."""

from __future__ import annotations

import argparse
import base64
import copy
import gzip
import hashlib
import json
import os
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import median

import tiktoken

HTML = (
    "<title>Balances</title><main><h1>Account</h1>"
    + "<p>Statement नमस्ते 世界</p>" * 40
    + "<button>Print</button><p hidden>WITHHELD</p></main>"
).encode()

WORK = r"""
import json,sys,time
clock=time.perf_counter_ns
entry=clock()
from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy
imported=clock()
url,start=sys.argv[1:]
with AeroBrowser('turbo',policy=NetworkPolicy(allow_networks=('127.0.0.1/32',))) as browser:
    result=browser.fetch(url)
    completed=clock()
    assert result['success'] and result['engine']=='turbo', result
    assert 'WITHHELD' not in str(result)
    assert 'playwright' not in sys.modules
    context=browser.turbo.transport._https_context()
    import ssl
    assert context.check_hostname and context.verify_mode==ssl.CERT_REQUIRED
print(json.dumps({'entry_to_import_ms':(imported-entry)/1e6,
                  'entry_to_result_ms':(completed-int(start))/1e6,
                  'fetch_from_import_ms':(completed-imported)/1e6,
                  'status_code':result['status_code'],
                  'markdown':result['markdown'],
                  'actions':result['actions'],
                  'tables':result['tables'],
                  'tokens':result['extracted_tokens'],
                  'canonical_tokens':result['serialized_output']['tokens'],
                  'canonical_bytes':result['serialized_output']['bytes'],
                  'serialized_result':{key:value for key,value in result.items() if key != 'serialized_output'},
                  'verified_tls':True},ensure_ascii=False))
"""


class Fixture(BaseHTTPRequestHandler):
    delay = 0.0
    request_count = 0
    last_duration_ms = None
    lock = threading.Lock()

    def do_GET(self):
        started = time.perf_counter()
        with self.lock:
            type(self).request_count += 1
        if self.path.startswith("/delay"):
            time.sleep(self.delay)
        self.send_response(200)
        self.send_header("Content-Length", str(len(HTML)))
        self.end_headers()
        self.wfile.write(HTML)
        type(self).last_duration_ms = (time.perf_counter() - started) * 1000

    def log_message(self, *args):
        return


def build_servers(stack: ExitStack, folder: Path):
    key, cert, trust = (folder / n for n in ("key.pem", "cert.pem", "trust.pem"))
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
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    trust.write_bytes(Path(ssl.get_default_verify_paths().cafile).read_bytes() + b"\n" + cert.read_bytes())
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    urls = {}
    for scheme in ("http", "https"):
        handler = type(f"{scheme.title()}Fixture", (Fixture,), {"delay": 0.0, "request_count": 0, "lock": threading.Lock()})
        server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), handler))
        if scheme == "https":
            server.socket = tls.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        stack.callback(thread.join)
        stack.callback(server.shutdown)
        urls[scheme] = f"{scheme}://127.0.0.1:{server.server_port}"
        urls[scheme + "_handler"] = handler
    return urls, trust


def digest_sources(root: Path) -> dict[str, str]:
    result = {}
    for section in ("aerobrowse", "rust_core/src", "benchmarks"):
        for path in sorted((root / section).rglob("*")):
            if (path.is_file() and path.suffix in {".py", ".rs", ".js", ".json"}
                    and "__pycache__" not in path.parts):
                result[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def independent_encoder(root: Path):
    token_root = root / "aerobrowse" / "token_data"
    manifest = json.loads((token_root / "manifest.json").read_text())
    spec = manifest["cl100k_base"]
    compressed = (token_root / "cl100k_base.tiktoken.gz").read_bytes()
    if hashlib.sha256(compressed).hexdigest() != spec["sha256"]:
        raise AssertionError("tokenizer compressed digest mismatch")
    raw = gzip.decompress(compressed)
    if hashlib.sha256(raw).hexdigest() != spec["raw_sha256"]:
        raise AssertionError("tokenizer raw digest mismatch")
    ranks = {
        base64.b64decode(token, validate=True): int(rank)
        for line in raw.splitlines()
        if line
        for token, rank in [line.split()]
    }
    return tiktoken.Encoding(
        name="independent-cl100k",
        pat_str=spec["pat_str"],
        mergeable_ranks=ranks,
        special_tokens=spec["special_tokens"],
    )


def canonical(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def normalized(value: dict, encoder) -> dict:
    data = copy.deepcopy(value)
    data.pop("elapsed_ms", None)
    for key in ("session_id", "request_id", "tab_id", "generation"):
        if data.get(key):
            data[key] = "0" * 32
    for action in data.get("actions", []):
        if action.get("generation"):
            action["generation"] = "0" * 32
            action["id"] = "0" * 32 + ":" + action["id"].rsplit(":", 1)[1]
    return data


def audit_row(row: dict, encoder) -> None:
    serialized = row["serialized_result"]
    payload = canonical(serialized)
    tokens = len(encoder.encode(payload, disallowed_special=()))
    size = len(payload.encode("utf-8"))
    if (tokens, size) != (row["canonical_tokens"], row["canonical_bytes"]):
        raise AssertionError({"expected": (tokens, size), "reported": (row["canonical_tokens"], row["canonical_bytes"])})
    markdown_tokens = len(encoder.encode(row["markdown"], disallowed_special=()))
    if markdown_tokens != row["tokens"]:
        raise AssertionError({"markdown_tokens": markdown_tokens, "reported": row["tokens"]})


def run(before: Path, after: Path, output: Path):
    before, after, output = (p.resolve() for p in (before, after, output))
    if not before.is_dir() or not after.is_dir():
        raise ValueError("Both source exports must exist")
    if output.exists() or output.is_relative_to(Path(__file__).resolve().parents[3]):
        raise ValueError("Output must be a new directory outside the checkout")
    pre, post = digest_sources(before), digest_sources(after)
    expected_change = {"aerobrowse/engine.py"}
    changed = {path for path in pre.keys() | post.keys() if pre.get(path) != post.get(path)}
    if changed != expected_change:
        raise ValueError({"unexpected_source_changes": sorted(changed)})
    output.mkdir(parents=True)
    (output / "source.json").write_text(
        json.dumps({"before": str(before), "after": str(after),
                    "before_files": len(pre), "after_files": len(post),
                    "changed_paths": sorted(changed),
                    "before_engine_sha256": pre["aerobrowse/engine.py"],
                    "after_engine_sha256": post["aerobrowse/engine.py"],
                    "python": sys.version}, indent=2)
    )
    encoder = independent_encoder(after)
    rows = []
    with ExitStack() as stack, tempfile.TemporaryDirectory() as tmp, (output / "raw.jsonl").open("x") as raw_file:
        tmp = Path(tmp)
        urls, trust = build_servers(stack, tmp)
        for round_number in range(1, 4):
            for scheme in ("http", "https"):
                handler = urls[scheme + "_handler"]
                for delay, suffix in ((0, "/plain"), (50, "/delay50")):
                    handler.delay = delay / 1000
                    order = [("before", before), ("after", after)]
                    if (round_number + delay // 50) % 2:
                        order.reverse()
                    common = []
                    for arm, source in order:
                        count_before = handler.request_count
                        handler.last_duration_ms = None
                        started = time.perf_counter_ns()
                        proc = subprocess.run(
                            [sys.executable, "-c", WORK, urls[scheme] + suffix, str(started)],
                            cwd=source,
                            env={**os.environ, "PYTHONPATH": str(source), "SSL_CERT_FILE": str(trust)},
                            capture_output=True,
                            text=True,
                            timeout=90,
                            check=False,
                        )
                        if proc.returncode != 0:
                            raise RuntimeError({"round": round_number, "test": scheme,
                                                "delay_ms": delay, "arm": arm,
                                                "stderr": proc.stderr[-4000:]})
                        data = json.loads(proc.stdout)
                        row = {"round": round_number, "test": scheme, "delay_ms": delay,
                               "arm": arm, "requests_received": handler.request_count - count_before, **data}
                        row["server_duration_ms"] = handler.last_duration_ms
                        if (row["requests_received"] != 1 or row["server_duration_ms"] is None
                                or not row["verified_tls"]):
                            raise RuntimeError({"invalid_work": row})
                        audit_row(row, encoder)
                        common.append(row)
                        rows.append(row)
                        raw_file.write(json.dumps(row, ensure_ascii=False) + "\n")
                        raw_file.flush()
                    left = normalized(common[0]["serialized_result"], encoder)
                    right = normalized(common[1]["serialized_result"], encoder)
                    if left != right:
                        raise AssertionError("Before/after output or exact token count differs")
                    stable_left = canonical(left)
                    stable_right = canonical(right)
                    stable_tokens = len(encoder.encode(stable_left, disallowed_special=()))
                    if stable_tokens != len(encoder.encode(stable_right, disallowed_special=())):
                        raise AssertionError("Normalized token count differs")
                    print(round_number, scheme, delay,
                          *(f"{item['arm']}={item['entry_to_result_ms']:.2f}ms" for item in common),
                          flush=True)
    summary = {"passed": True, "cells": len(rows), "successful_requests": sum(r["requests_received"] for r in rows),
               "tests": {}}
    for test, delay in dict.fromkeys((row["test"], row["delay_ms"]) for row in rows):
        series = {}
        for arm in ("before", "after"):
            values = [r["entry_to_result_ms"] for r in rows if r["test"] == test and r["delay_ms"] == delay and r["arm"] == arm]
            series[arm] = {"samples_ms": values, "median_ms": median(values), "min_ms": min(values), "max_ms": max(values)}
        low_before, high_before = series["before"]["min_ms"], series["before"]["max_ms"]
        low_after, high_after = series["after"]["min_ms"], series["after"]["max_ms"]
        gap = abs(series["before"]["median_ms"] - series["after"]["median_ms"])
        spread = max(high_before - low_before, high_after - low_after)
        series["classification"] = "within spread" if max(low_before, low_after) <= min(high_before, high_after) or gap <= spread else "outside observed spread"
        summary["tests"][f"{test}_delay_{delay}ms"] = series
    (output / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.before, args.after, args.output)
