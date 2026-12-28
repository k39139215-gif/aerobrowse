"""Sequential Linux benchmark. The privileged observer never runs an engine as root."""

import argparse
import hashlib
import json
import os
import platform
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil

from benchmarks.compatibility.fixtures import (
    HELD_OUT,
    ROOT,
    TRUTH,
    cases,
    fixture_servers,
)
from benchmarks.compatibility.metrics import process_tree_memory
from benchmarks.head_to_head.scoring import evaluate, summarize
from benchmarks.provenance import source_metadata


class Monitor:
    def __init__(self, pid):
        self.pid = pid
        self.peak = None
        self.samples = self.incomplete = self.count = 0
        self.errors: Counter[str] = Counter()
        self.seen: set[tuple[int, float]] = set()
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.index = 0

    def observe(self, index):
        with self.lock:
            self.samples += 1
            try:
                point = process_tree_memory(self.pid)
            except (OSError, psutil.Error) as exc:
                self.incomplete += 1
                self.errors[type(exc).__name__] += 1
                return
            self.count = max(self.count, point["processes"])
            if not point["complete"]:
                self.incomplete += 1
                self.errors.update(e["error"] for e in point["errors"])
                return
            self.seen.update((p["pid"], p["created_at"]) for p in point["members"])
            if self.peak is None or point["pss_bytes"] > self.peak["pss_bytes"]:
                self.peak = dict(point, request=index)

    def sample(self):
        while not self.stop.wait(0.1):
            self.observe(self.index)

    def receipt(self):
        races = {
            "NoSuchProcess",
            "FileNotFoundError",
            "ProcessLookupError",
            "ZombieProcess",
        }
        return {
            "peak": self.peak,
            "samples": self.samples,
            "incomplete": self.incomplete,
            "errors": dict(self.errors),
            "processes": self.count,
            "observed": sorted(self.seen),
            "valid": self.peak is not None and not (self.errors.keys() - races),
        }


def read_line(stream, deadline):
    data = bytearray()
    while len(data) < 8 * 1024 * 1024:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([stream], [], [], left)[0]:
            raise TimeoutError("Response deadline exceeded")
        chunk = os.read(stream.fileno(), 65536)
        if not chunk:
            raise EOFError("Unexpected end of stream")
        data.extend(chunk)
        if data.endswith(b"\n"):
            return json.loads(data)
    raise ValueError("Oversized response")


def send(proc, request):
    proc.stdin.write(json.dumps(request).encode() + b"\n")
    proc.stdin.flush()


def write_result(stream, row):
    stream.write(json.dumps(row, separators=(",", ":")) + "\n")
    stream.flush()
    os.fsync(stream.fileno())


def cleanup(proc, grace=5):
    proc.stdin.close()
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            return proc.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                pass
    return proc.wait(timeout=5)


def request(proc, engine, url, index, deadline, row):
    if engine == "R":
        send(proc, {"url": url})
        return read_line(proc.stdout, deadline)
    if engine in ("S", "P", "T", "B"):
        send(proc, url)
        return read_line(proc.stdout, deadline)
    if engine in ("N", "A"):
        number = index + 1
        send(proc, {"id": number, "operation": "navigate", "url": url})
        reply = read_line(proc.stdout, deadline)
        if reply.get("id") != number:
            raise ValueError("Unexpected native-session response ID")
        return reply

    def rpc(number, method, params):
        send(proc, {"jsonrpc": "2.0", "id": number, "method": method, "params": params})
        reply = read_line(proc.stdout, deadline)
        if reply.get("id") != number:
            raise ValueError("Unexpected MCP response ID")
        return reply.get("result", reply)

    if not index:
        row["handshake"] = rpc(
            1,
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "benchmark", "version": "1"},
            },
        )
        if row["handshake"].get("serverInfo", {}).get("version") != "0.2.9":
            raise ValueError("Unverified Obscura server version")
        send(
            proc,
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
        )
    navigation = {"url": url}
    if engine == "J":
        navigation["waitUntil"] = "networkidle0"
    raw: dict[str, Any] = {}
    for offset, name in enumerate(
        ("navigate", "markdown", "interactive_elements", "links")
    ):
        if name == "links" and not any(
            " a " in block["text"] for block in raw["interactive_elements"]["content"]
        ):
            break
        data = rpc(
            2 + index * 4 + offset,
            "tools/call",
            {"name": "browser_" + name, "arguments": navigation if not offset else {}},
        )
        raw[name] = data
        if data.get("isError") or "error" in data:
            break
    return raw


def survivors(seen):
    alive = []
    for pid, birth in seen:
        try:
            if psutil.Process(pid).create_time() == birth:
                alive.append(pid)
        except psutil.NoSuchProcess:
            pass
    return alive


def run_cell(
    case,
    base,
    engine,
    binary,
    round_number,
    *,
    cold_only=False,
    native_before=None,
    native_after=None,
    native_chromium=None,
    rust_binary=None,
):
    url = base + ("/" if "framework" in case else "/" + case["id"])
    if engine == "R":
        if rust_binary is None:
            raise ValueError("Engine R requires --rust-binary")
        args = [str(rust_binary), "turbo-session"]
    elif engine in ("S", "P", "T", "B"):
        args = [
            sys.executable,
            "-m",
            "benchmarks.head_to_head.worker",
            {
                "S": "turbo",
                "P": "turbo-python",
                "T": "turbo-native",
                "B": "fidelity",
            }[engine],
        ]
    elif engine in ("N", "A"):
        args = [str(native_before if engine == "N" else native_after), "native-session"]
    else:
        args = [str(binary), "mcp", "--allow-private-network"]
    # One pre-exec handshake removes cgroup setup from cold time on every side.
    command = [
        "bash",
        "scripts/run-portable-linux.sh",
        "--",
        "bash",
        "-c",
        'echo $$; read -r start && exec "$@"',
        "benchmark",
        *args,
    ]
    env = {k: os.environ[k] for k in ("PATH", "LANG") if k in os.environ}
    # Resolve the unprivileged workload account even for a root observer.
    import pwd

    env.update(HOME=pwd.getpwuid(1000).pw_dir, PYTHONNOUSERSITE="1")
    if engine == "R":
        env["AEROBROWSE_ALLOW_NETWORKS"] = "127.0.0.1/32"
    if engine == "P":
        env["AEROBROWSE_RUST_TURBO_BINARY"] = "/aerobrowse-python-fallback-disabled"
    if engine == "T":
        env["AEROBROWSE_EXPERIMENTAL_NATIVE_TURBO"] = "1"
    if engine in ("N", "A"):
        if not native_chromium:
            raise ValueError("Native cold rows require an explicit Chromium binary")
        env.update(
            AEROBROWSE_CHROMIUM=str(native_chromium),
            AEROBROWSE_NATIVE_ALLOW_NETWORKS="127.0.0.1/32",
        )
    row: dict[str, Any] = {
        "id": case["id"],
        "round": round_number,
        "engine": engine,
        "url": url,
        "base": base,
        "started": datetime.now(UTC).isoformat(),
        "load": os.getloadavg(),
        "requests": [],
    }
    with (
        tempfile.TemporaryFile() as log,
        subprocess.Popen(
            command,
            cwd=ROOT,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
            start_new_session=True,
        ) as proc,
    ):
        try:
            pid = read_line(proc.stdout, time.monotonic() + 15)
            child = psutil.Process(pid)
            if child.ppid() != proc.pid or child.uids().effective != 1000:
                raise RuntimeError("Unexpected workload identity")
            monitor = Monitor(pid)
            thread = threading.Thread(target=monitor.sample)
            thread.start()
            try:
                for i in range(1 if cold_only else 21):
                    monitor.index = i
                    start = time.monotonic()
                    try:
                        if not i:
                            send(proc, "start")
                        raw = request(proc, engine, url, i, start + 60, row)
                    except (EOFError, OSError, ValueError) as exc:
                        row["transport_failure"] = {
                            "request": i,
                            "error": repr(exc),
                            "elapsed": time.monotonic() - start,
                        }
                        break
                    elapsed = (time.monotonic() - start) * 1000
                    monitor.observe(i)
                    if engine == "R" and not i:
                        # Inspect the process after exec, outside the cold interval.
                        exe, argv = child.exe(), child.cmdline()
                        if not os.path.samefile(exe, rust_binary) or argv != args:
                            raise RuntimeError("Unexpected Rust CLI workload")
                        row["rust_cli"] = {"pid": pid, "exe": exe, "argv": argv}
                    metrics = evaluate(case, base, engine, raw)
                    row["requests"].append(
                        {"ms": elapsed, "raw": raw, "metrics": metrics}
                    )
            finally:
                monitor.stop.set()
                thread.join()
        finally:
            row["exit"] = cleanup(proc)
            log.seek(max(0, log.tell() - 4096))
            row["stderr_tail"] = log.read().decode(errors="replace")
        row["memory"] = monitor.receipt()
        row["survivors"] = survivors(monitor.seen | {(pid, child.create_time())})
        row["wrapper_cgroup_left"] = Path(
            f"/sys/fs/cgroup/aerobrowse-portable-check-{proc.pid}"
        ).exists()
    times = [r["ms"] if r["metrics"] else None for r in row["requests"]]
    row["cold_ms"], row["warm_ms"] = summarize(times or [None])
    return row


def inputs(binary, native_before=None, native_after=None, rust_binary=None):
    files = [binary, binary.with_name("obscura-worker"), TRUTH, HELD_OUT]
    expected = [
        "60854148589163010259b991b2170c56413bb8f8a97420ac429ab6005fe4a2da",
        "295f2aed2c2f1d7930fe541cb4ed1af22b82cf479eadca3fdb2b7de504f46e87",
        "f91a319611a1dd26a41ebc64d4175ff073dbe365806735ef625dc0fd81faf8b6",
        "0e59fc393877604b378b114ea86d740ad96b78dfa43a59cacf250300ed2418c3",
    ]
    fixtures = TRUTH.parent
    files.extend(
        fixtures / name / "dist" / "app.js" for name in ("react", "vue", "angular")
    )
    files.append(fixtures / "nextjs" / ".next" / "BUILD_ID")
    files.extend(p for p in (native_before, native_after, rust_binary) if p is not None)
    digests = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    if list(digests.values())[:4] != expected:
        raise RuntimeError("Binary or ground truth differs from registration")
    return digests


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cold-only", action="store_true")
    parser.add_argument("--engines", default="SBDJ")
    parser.add_argument(
        "--rust-binary",
        type=Path,
        help="Release aerobrowse executable for R (turbo-session)",
    )
    parser.add_argument("--native-before", type=Path)
    parser.add_argument("--native-after", type=Path)
    parser.add_argument("--native-chromium", type=Path)
    args = parser.parse_args()
    if (
        args.output.resolve().is_relative_to(ROOT)
        or sys.gettrace()
        or sys.getprofile()
        or sys._xoptions.get("tracemalloc")
    ):
        parser.error("Use external output and disable tracing")
    if (
        not args.engines
        or len(set(args.engines)) != len(args.engines)
        or set(args.engines) - set("SBDJNAPTR")
    ):
        parser.error("Engines must be unique letters from S, B, D, J, N, A, P, T and R")
    rust_binary = None
    if "R" in args.engines:
        if not args.rust_binary:
            parser.error("Engine R requires --rust-binary")
        rust_binary = args.rust_binary.resolve()
        if not rust_binary.is_file() or not os.access(rust_binary, os.X_OK):
            parser.error("--rust-binary must be an executable file")
        with rust_binary.open("rb") as executable:
            if executable.read(4) != b"\x7fELF":
                parser.error("Engine R requires a compiled Linux ELF executable")
    if "N" in args.engines and not args.native_before:
        parser.error("Engine N requires --native-before")
    if "A" in args.engines and not args.native_after:
        parser.error("Engine A requires --native-after")
    if set(args.engines) & {"N", "A"} and not args.native_chromium:
        parser.error("Native engines require --native-chromium")
    binary = args.binary.resolve()
    native_before = args.native_before.resolve() if args.native_before else None
    native_after = args.native_after.resolve() if args.native_after else None
    native_chromium = args.native_chromium.resolve() if args.native_chromium else None
    paths = inputs(binary, native_before, native_after, rust_binary)
    sys.path.insert(0, str(TRUTH.parent))
    from test_frameworks import server

    args.output.mkdir(exist_ok=False)
    meta = {
        "source": source_metadata(),
        "inputs": paths,
        "platform": platform.platform(),
        "python": sys.version,
        "executable": sys.executable,
        "cpus": len(os.sched_getaffinity(0)),
        "tracing": False,
        "node": subprocess.check_output(["node", "--version"], text=True).strip(),
        "cold_only": args.cold_only,
        "requests_per_cell": 1 if args.cold_only else 21,
        "engines": args.engines,
        "engine_labels": {
            engine: {
                "S": "registered AeroBrowse Turbo",
                "P": "Python Turbo fallback, enforced",
                "T": "opt-in native PyO3 Turbo",
                "R": "standalone Rust CLI (turbo-session)",
            }.get(engine, engine)
            for engine in args.engines
        },
    }
    if rust_binary is not None:
        meta["binary_bytes"] = {
            str(p): p.stat().st_size
            for p in (rust_binary, binary, binary.with_name("obscura-worker"))
        }
    (args.output / "source.json").write_text(json.dumps(meta, indent=2))
    held = json.loads(HELD_OUT.read_bytes())
    pages = {"/" + c["id"]: c["html"] for c in held}
    pages["/sponsor"] = "<p>Sponsor copy</p>"
    with ExitStack() as stack, (args.output / "results.jsonl").open("x") as stream:
        common = stack.enter_context(fixture_servers(pages))
        origins = {
            c["id"]: stack.enter_context(server(c["framework"]))
            if "framework" in c
            else common
            for c in cases() + held
        }
        for r in range(3):
            for f, case in enumerate(cases() + held):
                shift = (f + r) % len(args.engines)
                for engine in args.engines[shift:] + args.engines[:shift]:
                    row = run_cell(
                        case,
                        origins[case["id"]],
                        engine,
                        binary,
                        r + 1,
                        cold_only=args.cold_only,
                        native_before=native_before,
                        native_after=native_after,
                        native_chromium=native_chromium,
                        rust_binary=rust_binary,
                    )
                    write_result(stream, row)
                    print(
                        r + 1,
                        case["id"],
                        engine,
                        row["exit"],
                        len(row["requests"]),
                        row["cold_ms"],
                        row["warm_ms"],
                        row["memory"]["valid"],
                        flush=True,
                    )
                    if row["survivors"] or row["wrapper_cgroup_left"]:
                        raise RuntimeError("Unresolved cleanup, see raw row")
    if (
        paths != inputs(binary, native_before, native_after, rust_binary)
        or source_metadata() != meta["source"]
    ):
        raise RuntimeError("Changed inputs")


if __name__ == "__main__":
    main()
