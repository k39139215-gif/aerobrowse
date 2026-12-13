"""Repeat cold fetches against two Linux exports and an overlap-off control."""

import hashlib
import json
import os
import ssl
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
from pathlib import Path
from statistics import median
from threading import Thread

from baseline.cold import HTML, MCP, WORK, Site


class Delay(Site):
    def do_GET(self):
        if self.path == "/50":
            time.sleep(0.05)
        super().do_GET()


# Same process-launch boundary and payload as the baseline. Any context probe
# happens after receipt. Avoid overwriting the first TLS mark in profile mode.
FETCH = WORK.replace(
    "marks[label] = (clock()-begin)/1e6", "marks.setdefault(label, (clock()-begin)/1e6)"
).replace(
    "marks = {}",
    """marks = {}
if mode == 'control':
    import aerobrowse.turbo
    aerobrowse.turbo.prewarm = lambda: None""",
)


def fixtures(stack, tmp):
    crt, key, trust = [tmp / path for path in ("crt", "key", "trust")]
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
        capture_output=True,
    )
    trust.write_bytes(
        Path(ssl.get_default_verify_paths().cafile).read_bytes()
        + b"\n"
        + crt.read_bytes()
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(crt, key)
    servers = {}
    for protocol in ("http", "https"):
        server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), Delay))
        if protocol == "https":
            server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        stack.callback(thread.join)
        stack.callback(server.shutdown)
        servers[protocol] = f"{protocol}://127.0.0.1:{server.server_port}"
    return servers, trust


def run(before, after, out):
    for tree in (before, after):
        assert tree.is_absolute() and not tree.resolve().is_relative_to("/mnt")
    with ExitStack() as stack, out.open("x") as stream:
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        servers, trust = fixtures(stack, tmp)
        for i in range(3):
            for scheme, delay in [
                ("http", 0),
                ("http", 50),
                ("https", 0),
                ("https", 50),
                ("profile", 0),
                ("mcp", 0),
            ]:
                url = servers.get(scheme, servers["https"]) + ("/50" if delay else "/")
                pair = [("before", before), ("after", after)]
                if i % 2:
                    pair.reverse()
                if scheme in servers:
                    pair.insert((2 + i) % 3, ("control", after))
                for arm, path in pair:
                    mode = (
                        scheme
                        if scheme not in servers
                        else "control"
                        if arm == "control"
                        else "cold"
                    )
                    env = {
                        **os.environ,
                        "SSL_CERT_FILE": str(trust),
                        "PYTHONPATH": str(path),
                    }
                    cmd = [
                        sys.executable,
                        "-c",
                        MCP if scheme == "mcp" else FETCH,
                        url,
                        mode,
                    ]
                    data = json.loads(
                        subprocess.run(
                            [*cmd, str(time.perf_counter_ns())],
                            cwd=tmp,
                            env=env,
                            stdout=subprocess.PIPE,
                            timeout=90,
                            check=True,
                        ).stdout
                    )
                    row = {
                        "round": i + 1,
                        "arm": arm,
                        "test": scheme,
                        "delay": delay,
                        "python": sys.version.split()[0],
                        "html": hashlib.sha256(HTML).hexdigest(),
                        "load": os.getloadavg(),
                        **data,
                    }
                    print(json.dumps(row, ensure_ascii=False), file=stream, flush=True)
                    print(
                        i + 1,
                        scheme,
                        delay,
                        arm,
                        data.get("total", data.get("first_envelope")),
                        flush=True,
                    )


def report(path):
    from benchmarks.head_to_head.scoring import compare

    rows = list(map(json.loads, path.read_text().splitlines()))
    assert len(rows) == 48
    for test, delay in dict.fromkeys((r["test"], r["delay"]) for r in rows):
        group = [r for r in rows if (r["test"], r["delay"]) == (test, delay)]
        if test == "mcp":
            assert len({r["tokens"] for r in group}) == 1
            assert all(r["ready"] == int(r["arm"] == "after") for r in group)
            keys = ["first_envelope", "lifespan_entry"]
        else:
            assert all(r["shared"] == (r["arm"] != "before") for r in group)
            assert (
                len(
                    {
                        json.dumps(
                            {
                                k: v
                                for k, v in r["result"].items()
                                if k
                                not in ("elapsed_ms", "session_id", "serialized_output")
                            },
                            sort_keys=True,
                        )
                        for r in group
                    }
                )
                == 1
            )
            keys = (
                ["total", "imports"]
                if test != "profile"
                else ["tokenizer", "context", "connect", "prune", "second_context"]
            )
        for key in keys:
            series = {}
            for arm in ("before", "after", "control"):
                selected = [r for r in group if r["arm"] == arm]
                if not selected:
                    continue
                assert [r["round"] for r in selected] == [1, 2, 3]
                vals = [r[key] if key in r else r["marks"][key] for r in selected]
                series[arm] = vals
                print(
                    test,
                    delay,
                    key,
                    arm,
                    *(f"{f(vals):.2f}" for f in (median, min, max)),
                    compare(series["after"], vals)
                    if arm != "before" and arm != "after"
                    else "",
                )
            print("vs before", compare(series["after"], series["before"]))


if __name__ == "__main__":
    if len(sys.argv) == 4:
        run(*map(Path, sys.argv[1:]))
    report(Path(sys.argv[-1]))
