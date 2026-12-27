"""Owned SDK before/after timing with independent exact token and work audits."""

import cProfile
import hashlib
import json
import os
import pstats
import subprocess
import sys
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import median
from threading import Thread

from benchmarks.provenance import source_metadata

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

HTML = b"""<!doctype html><html><head><title>CPU accounting fixture</title></head>
<body><main><h1>Owned account balance 42</h1><p>This controlled static form
contains a public balance and labelled actions. It is served on a permitted
loopback origin for repeatable supervised SDK measurements.</p>
<label>Name<input name='name'></label><button>Save</button>
<a href='/report'>Report</a><span hidden>PRIVATE_HIDDEN</span></main></body></html>"""


def child(url, loops, launch_ns, profile):
    import psutil

    from aerobrowse.sdk import AeroBrowser
    from aerobrowse.security import NetworkPolicy

    rows = []
    source = source_metadata()
    with AeroBrowser(
        "turbo", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        worker = browser._worker
        pid = None
        for i in range(loops + 1):
            start = time.perf_counter_ns()
            page = browser.fetch(url)
            end = time.perf_counter_ns()
            assert page["success"], page
            assert page["engine"] == "turbo"
            rows.append(
                {
                    "index": i,
                    "call_ms": (end - start) / 1e6,
                    "launch_to_first_result_ms": (end - launch_ns) / 1e6
                    if not i
                    else None,
                    "page": page,
                }
            )
            pid = worker.pid
        micro = []
        for _ in range(7):
            start = time.perf_counter_ns()
            for _ in range(500):
                worker._check_resource_limits()
            micro.append((time.perf_counter_ns() - start) / 500 / 1e3)
        if profile:
            profiler = cProfile.Profile()
            profiler.enable()
            for _ in range(50):
                assert browser.fetch(url)["success"]
            profiler.disable()
            profiler.dump_stats(profile)
        cpu = worker.group.cpu_seconds()
    assert not psutil.pid_exists(pid)
    assert not psutil.Process().children(recursive=True)
    return {
        "pid": os.getpid(),
        "source": source,
        "rows": rows,
        "micro_us_per_resource_check": micro,
        "worker_cpu_seconds": cpu,
        "remaining_children": 0,
        "group_removed": browser._pool.group is None
        or not browser._pool.group.path.exists(),
    }


def classify(after, before):
    gap = median(after) - median(before)
    if not gap:
        return "tie"
    if max(min(after), min(before)) <= min(max(after), max(before)) or abs(gap) <= max(
        max(after) - min(after), max(before) - min(before)
    ):
        return "within_spread"
    return "higher" if gap > 0 else "lower"


def run(before, after, output, replay=False):
    sys.path.insert(0, str(ROOT / "evidence/cold-start"))
    from equivalence import audit_page, encoder, normalized

    output.mkdir(exist_ok=replay)
    if os.getuid() == 0:
        os.chown(output, 1000, 1000)
    counts = Counter()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            counts[self.path] += 1
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(HTML)))
            self.end_headers()
            self.wfile.write(HTML)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    enc = encoder()
    canonical = None
    measured = (
        [json.loads(line) for line in (output / "raw.jsonl").read_text().splitlines()]
        if replay
        else []
    )
    if replay:
        assert len(measured) == 10
        assert len({(r["round"], r["arm"]) for r in measured}) == 10
        for row in measured:
            assert len(row["rows"]) == row["server_requests"] == 31
            for observation in row["rows"]:
                audit_page(observation["page"], enc)
    try:
        with (output / "raw.jsonl").open(
            "a" if replay else "x", encoding="utf-8"
        ) as stream:
            for round_number in [] if replay else range(1, 6):
                arms = [("before", before), ("after", after)]
                if round_number % 2 == 0:
                    arms.reverse()
                for arm, source in arms:
                    route = f"/measure/{round_number}/{arm}"
                    url = f"http://127.0.0.1:{server.server_port}{route}"
                    launched = time.perf_counter_ns()
                    cmd = [
                        "bash",
                        str(source / "scripts/run-portable-linux.sh"),
                        "--",
                        sys.executable,
                        str(HERE / "cpu_overhead.py"),
                        "child",
                        url,
                        "30",
                        str(launched),
                    ]
                    result = subprocess.run(
                        cmd,
                        cwd=source,
                        env={**os.environ, "PYTHONPATH": str(source)},
                        capture_output=True,
                        timeout=120,
                        check=False,
                    )
                    (output / f"{round_number}-{arm}.stderr").write_bytes(result.stderr)
                    assert result.returncode == 0, result.stderr.decode()[-3000:]
                    data = json.loads(result.stdout)
                    assert len(data["rows"]) == counts[route] == 31
                    assert data["remaining_children"] == 0 and data["group_removed"]
                    for observation in data["rows"]:
                        page = observation["page"]
                        audit_page(page, enc)
                        assert "Owned account balance 42" in page["markdown"]
                        assert "PRIVATE_HIDDEN" not in json.dumps(page)
                        assert [a["label"] for a in page["actions"]] == [
                            "Name",
                            "Save",
                            "Report",
                        ]
                        comparable = normalized(page, enc)
                        comparable["url"] = "owned://cpu-accounting"
                        comparable.pop("serialized_output")
                        if canonical is None:
                            canonical = comparable
                        assert canonical == comparable
                    row = {
                        "round": round_number,
                        "arm": arm,
                        "load": os.getloadavg(),
                        "server_requests": counts[route],
                        **data,
                    }
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                    stream.flush()
                    measured.append(row)
                    print(round_number, arm, data["rows"][0]["call_ms"], flush=True)
        summary = {
            "claim": "Measure the CPU boundary fix on one owned supervised static navigation path.",
            "before": str(before),
            "after": str(after),
            "python": sys.version,
            "cpu_count": os.cpu_count(),
            "fixture_sha256": hashlib.sha256(HTML).hexdigest(),
            "verified_results": 310,
            "server_requests": sum(r["server_requests"] for r in measured),
            "errors": 0,
            "comparisons": {},
        }
        metrics = {
            "cold_sdk_ms": lambda r: r["rows"][0]["call_ms"],
            "cold_launch_ms": lambda r: r["rows"][0]["launch_to_first_result_ms"],
            "warm_sdk_ms": lambda r: median(p["call_ms"] for p in r["rows"][1:]),
            "resource_check_us": lambda r: median(r["micro_us_per_resource_check"]),
        }
        for name, value in metrics.items():
            values = {
                arm: [value(r) for r in measured if r["arm"] == arm]
                for arm in ("before", "after")
            }
            summary["comparisons"][name] = {
                **{
                    arm: {
                        "rounds": v,
                        "median": median(v),
                        "minimum": min(v),
                        "maximum": max(v),
                    }
                    for arm, v in values.items()
                },
                "after_classification": classify(values["after"], values["before"]),
            }
        route = "/profile/after"
        profile_path = output / "sdk.prof"
        result = subprocess.run(
            [
                "bash",
                str(after / "scripts/run-portable-linux.sh"),
                "--",
                sys.executable,
                str(HERE / "cpu_overhead.py"),
                "child",
                f"http://127.0.0.1:{server.server_port}{route}",
                "0",
                str(time.perf_counter_ns()),
                str(profile_path),
            ],
            cwd=after,
            env={**os.environ, "PYTHONPATH": str(after)},
            capture_output=True,
            timeout=120,
            check=False,
        )
        (
            output / ("profile-recovered.stderr" if replay else "profile.stderr")
        ).write_bytes(result.stderr)
        assert result.returncode == 0, result.stderr.decode()[-3000:]
        assert counts[route] == 51
        (output / "profile.json").write_bytes(result.stdout)
        profile = pstats.Stats(str(profile_path))
        with (output / "profile.txt").open("w") as stream:
            profile.stream = stream
            profile.sort_stats("cumulative").print_stats(35)
        summary["profile_total_seconds"] = profile.total_tt
        summary["profile_resource_functions"] = [
            {
                "file": key[0],
                "line": key[1],
                "function": key[2],
                "calls": data[1],
                "self_seconds": data[2],
                "cumulative_seconds": data[3],
            }
            for key, data in profile.stats.items()
            if key[0].endswith("aerobrowse/runtime.py")
            and key[2] in {"_check_resource_limits", "_check_cpu_budget", "cpu_seconds"}
        ]
        (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps(summary, indent=2), flush=True)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == "__main__":
    if sys.argv[1] == "child":
        print(
            json.dumps(
                child(
                    sys.argv[2],
                    int(sys.argv[3]),
                    int(sys.argv[4]),
                    sys.argv[5] if len(sys.argv) > 5 else None,
                ),
                ensure_ascii=False,
            ),
            flush=True,
        )
    elif sys.argv[1] == "resume":
        run(*(Path(value).resolve() for value in sys.argv[2:]), replay=True)
    else:
        run(*(Path(value).resolve() for value in sys.argv[1:]))
