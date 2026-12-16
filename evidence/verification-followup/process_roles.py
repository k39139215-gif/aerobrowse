"""Observe owned current process trees and retain role and identity evidence."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from statistics import median

import psutil

from benchmarks.compatibility.fixtures import cases, fixture_servers
from benchmarks.compatibility.metrics import parse_pss
from benchmarks.head_to_head.runner import cleanup, read_line, send, survivors
from benchmarks.head_to_head.scoring import evaluate
from benchmarks.provenance import source_metadata

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def role(command, name, index, mode):
    if index == 0:
        return (
            "Python direct-engine worker" if mode == "direct" else "Python SDK parent"
        )
    if "--guardian" in command and "aerobrowse.runtime" in command:
        return "Python cleanup guardian"
    if "--worker" in command and "aerobrowse.runtime" in command:
        return "Python supervised worker"
    if (
        command
        and Path(command[0]).name == "node"
        and "run-driver" in command
        and any("playwright" in part and part.endswith("/cli.js") for part in command)
    ):
        return "Playwright Node driver"
    if name == "bwrap":
        return "Bubblewrap namespace helper"
    if (
        len(command) >= 2
        and Path(command[0]).name in {"sh", "dash", "bash"}
        and Path(command[1]).name == "chromium"
        and Path(command[1]).parent.name.startswith("aero-launch-")
    ):
        return "AeroBrowse launch script"
    if name in {"chrome", "chromium", "headless_shell", "chrome-headless-shell"}:
        kind = next((arg[7:] for arg in command if arg.startswith("--type=")), None)
        if kind == "utility":
            service = next(
                (
                    arg.split("=", 1)[1]
                    for arg in command
                    if arg.startswith("--utility-sub-type=")
                ),
                "unknown",
            )
            return "Chromium utility " + service
        return "Chromium " + (kind or "browser main")
    if "crashpad" in name:
        return "Chromium crash handler"
    return "Unknown"


def point(pid, mode):
    parent = psutil.Process(pid)
    members = [parent, *parent.children(recursive=True)]
    records, errors = [], []
    for index, process in enumerate(members):
        try:
            birth = process.create_time()
            base = Path("/proc") / str(process.pid)
            command = process.cmdline()
            name = process.name()
            row = {
                "pid": process.pid,
                "created_at": birth,
                "parent_pid": process.ppid(),
                "name": name,
                "exe": process.exe(),
                "command": command,
                "role": role(command, name, index, mode),
                "pss_bytes": parse_pss((base / "smaps_rollup").read_text()),
                "rss_bytes": process.memory_info().rss,
                "network_namespace": os.readlink(base / "ns/net"),
                "mount_namespace": os.readlink(base / "ns/mnt"),
                "pid_namespace": os.readlink(base / "ns/pid"),
            }
            if not process.is_running() or process.create_time() != birth:
                raise ProcessLookupError(
                    "PID identity changed during role and memory reads"
                )
            records.append(row)
        except (OSError, ValueError, psutil.Error) as exc:
            errors.append({"pid": process.pid, "error": type(exc).__name__})
    return {
        "complete": not errors and len(records) == len(members),
        "members": records,
        "processes": len(members),
        "pss_bytes": sum(p["pss_bytes"] for p in records) if not errors else None,
        "errors": errors,
    }


class Monitor:
    def __init__(self, pid, mode, stream):
        self.pid, self.mode, self.stream = pid, mode, stream
        self.lock, self.stop = threading.Lock(), threading.Event()
        self.peak = None
        self.seen = set()
        self.samples = self.incomplete = self.maximum = 0
        self.errors = Counter()
        self.index = -1

    def observe(self):
        with self.lock:
            self.samples += 1
            try:
                reading = point(self.pid, self.mode)
            except (OSError, psutil.Error) as exc:
                reading = {
                    "complete": False,
                    "members": [],
                    "errors": [{"error": type(exc).__name__}],
                }
            self.stream.write(
                json.dumps({"sample": self.samples, "request": self.index, **reading})
                + "\n"
            )
            self.stream.flush()
            self.seen.update((p["pid"], p["created_at"]) for p in reading["members"])
            if not reading["complete"]:
                self.incomplete += 1
                self.errors.update(e["error"] for e in reading["errors"])
                return
            self.maximum = max(self.maximum, reading["processes"])
            if self.peak is None or reading["pss_bytes"] > self.peak["pss_bytes"]:
                self.peak = {"sample": self.samples, "request": self.index, **reading}

    def sample(self):
        while not self.stop.wait(0.1):
            self.observe()


def child(mode):
    if mode == "direct":
        from aerobrowse.engine import AeroBrowser
    else:
        from aerobrowse.sdk import AeroBrowser
    from aerobrowse.security import NetworkPolicy

    with AeroBrowser(
        "fidelity", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        for line in sys.stdin:
            url = json.loads(line)
            if url == "close":
                break
            print(json.dumps(browser.fetch(url)), flush=True)
    assert not psutil.Process().children(recursive=True)
    print(json.dumps({"closed": True, "children": 0}), flush=True)


def cell(case, base, mode, round_number, output):
    name = f"{case['id']}-{mode}-{round_number}"
    url = base + ("/" if "framework" in case else "/" + case["id"])
    command = [
        "bash",
        "scripts/run-portable-linux.sh",
        "--",
        "bash",
        "-c",
        'echo $$; read -r start && exec "$@"',
        "role-probe",
        sys.executable,
        str(HERE / "process_roles.py"),
        "child",
        mode,
    ]
    row = {
        "fixture": case["id"],
        "mode": mode,
        "round": round_number,
        "url": url,
        "load": os.getloadavg(),
        "requests": [],
    }
    with (
        tempfile.TemporaryFile() as stderr,
        (output / (name + "-samples.jsonl")).open("x") as samples,
    ):
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=stderr,
            start_new_session=True,
        )
        try:
            pid = read_line(process.stdout, time.monotonic() + 15)
            monitored = psutil.Process(pid)
            assert (
                monitored.ppid() == process.pid and monitored.uids().effective == 1000
            )
            identity = (pid, monitored.create_time())
            monitor = Monitor(pid, mode, samples)
            thread = threading.Thread(target=monitor.sample)
            thread.start()
            try:
                for index in range(21):
                    monitor.index = index
                    start = time.perf_counter_ns()
                    if index == 0:
                        send(process, "start")
                    send(process, url)
                    page = read_line(process.stdout, time.monotonic() + 60)
                    elapsed = (time.perf_counter_ns() - start) / 1e6
                    monitor.observe()
                    scored = evaluate(case, base, "B", page)
                    row["requests"].append(
                        {"ms": elapsed, "raw": page, "score": scored}
                    )
                    assert page["success"] and scored is not None, page
                    assert (
                        not scored["missing_strings"] and not scored["leaked_strings"]
                    ), scored
                    assert (
                        not scored["missing_actions"] and not scored["extra_actions"]
                    ), scored
            finally:
                monitor.stop.set()
                thread.join()
            send(process, "close")
            assert read_line(process.stdout, time.monotonic() + 15) == {
                "closed": True,
                "children": 0,
            }
        finally:
            row["exit"] = cleanup(process)
            stderr.seek(0)
            (output / (name + ".stderr")).write_bytes(stderr.read())
        row["survivors"] = survivors(monitor.seen | {identity})
        row["wrapper_cgroup_left"] = Path(
            f"/sys/fs/cgroup/aerobrowse-portable-check-{process.pid}"
        ).exists()
        row["memory"] = {
            "peak": monitor.peak,
            "samples": monitor.samples,
            "incomplete": monitor.incomplete,
            "errors": dict(monitor.errors),
            "maximum_processes": monitor.maximum,
        }
    assert row["exit"] == 0 and not row["survivors"] and not row["wrapper_cgroup_left"]
    assert monitor.peak and monitor.peak["complete"]
    assert not (
        monitor.errors.keys()
        - {"NoSuchProcess", "FileNotFoundError", "ProcessLookupError", "ZombieProcess"}
    )
    return row


def run(output):
    output.mkdir()
    before = source_metadata()
    sys.path.insert(0, str(ROOT / "tests/compatibility"))
    from test_frameworks import server

    rows = []
    with ExitStack() as stack, (output / "raw.jsonl").open("x") as stream:
        common = stack.enter_context(fixture_servers())
        angular = stack.enter_context(server("angular"))
        selected = [
            next(c for c in cases() if c["id"] == name)
            for name in ("forms-ssr", "same-frame-ssr", "angular")
        ]
        for round_number in range(1, 4):
            for case in selected:
                for mode in (
                    ("direct", "sdk") if round_number % 2 else ("sdk", "direct")
                ):
                    row = cell(
                        case,
                        angular if case["id"] == "angular" else common,
                        mode,
                        round_number,
                        output,
                    )
                    stream.write(json.dumps(row) + "\n")
                    stream.flush()
                    rows.append(row)
                    print(
                        round_number,
                        case["id"],
                        mode,
                        row["memory"]["peak"]["pss_bytes"] / 1024**2,
                        flush=True,
                    )
    assert source_metadata() == before
    assert len(rows) == 18
    summaries = []
    for case in selected:
        for mode in ("direct", "sdk"):
            group = [
                r for r in rows if r["fixture"] == case["id"] and r["mode"] == mode
            ]
            pss = [r["memory"]["peak"]["pss_bytes"] for r in group]
            representatives = sorted(
                group, key=lambda r: r["memory"]["peak"]["pss_bytes"]
            )
            chosen = representatives[1]
            roles = {}
            for member in chosen["memory"]["peak"]["members"]:
                item = roles.setdefault(member["role"], {"count": 0, "pss_bytes": 0})
                item["count"] += 1
                item["pss_bytes"] += member["pss_bytes"]
            summaries.append(
                {
                    "fixture": case["id"],
                    "mode": mode,
                    "pss_bytes": pss,
                    "median_bytes": median(pss),
                    "minimum_bytes": min(pss),
                    "maximum_bytes": max(pss),
                    "processes": [r["memory"]["peak"]["processes"] for r in group],
                    "selected_round": chosen["round"],
                    "roles_at_selected_peak": roles,
                }
            )
    result = {
        "source": before,
        "python": sys.version,
        "cells": 18,
        "verified_requests": 378,
        "host_network_namespace": os.readlink("/proc/self/ns/net"),
        "host_mount_namespace": os.readlink("/proc/self/ns/mnt"),
        "errors": 0,
        "summaries": summaries,
    }
    (output / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "child":
        child(sys.argv[2])
    else:
        run(Path(sys.argv[1]).resolve())
