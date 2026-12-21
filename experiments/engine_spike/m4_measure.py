"""Registered M4 measurement helpers for the owned engine spike."""

import json
import os
import selectors
import statistics
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import psutil

from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import cases, fixture_servers
from benchmarks.compatibility.metrics import score
from benchmarks.provenance import source_metadata
from experiments.engine_spike.runtime import ExperimentalBrowser

ROOT = Path(__file__).resolve().parents[2]
TARGETS = {
    "react",
    "vue",
    "angular",
    "forms-ssr",
    "forms-csr",
    "lazy-ssr",
    "lazy-csr",
    "routing-ssr",
    "routing-csr",
    "tables-ssr",
    "tables-csr",
    "same-frame-ssr",
    "same-frame-csr",
    "cross-frame-ssr",
    "cross-frame-csr",
    "shadow-ssr",
    "shadow-csr",
}


def schedule():
    selected = [case for case in cases() if case["id"] in TARGETS]
    assert len(selected) == 17
    order = []
    for round_number in range(1, 4):
        for index, case in enumerate(selected):
            order.append((round_number, case, index))
    return order


def round_spread(values):
    if len(values) != 3 or None in values:
        return {"values": values, "status": "n/a", "median": None, "range": None}
    return {
        "values": values,
        "status": "measured",
        "median": statistics.median(values),
        "range": max(values) - min(values),
    }


def compliant(row):
    def score_passes(value):
        return bool(
            isinstance(value, dict)
            and value.get("success") is True
            and not value.get("missing_strings")
            and not value.get("leaked_strings")
            and not value.get("missing_actions")
            and not value.get("extra_actions")
            and all(cell.get("matched") is True for cell in value.get("table_cells", []))
            and all(state.get("matched") is True for state in value.get("action_states", []))
        )

    samples = row.get("process_samples", [])
    cold = row.get("cold_event", {})
    warm_pages = row.get("warm_pages", [])
    return (
        row.get("returncode") == 0
        and not row.get("timed_out", False)
        and row.get("latency_ms") is not None
        and row["latency_ms"] < 300
        and row.get("peak_pss_bytes") is not None
        and row["peak_pss_bytes"] < 100 * 2**20
        and row.get("processes") == 1
        and row.get("sample_count", 0) > 0
        and row.get("incomplete_sampling_count") == 0
        and all(sample.get("complete") is True for sample in samples)
        and score_passes(cold.get("score"))
        and len(warm_pages) == 20
        and all(
            page.get("success") is True
            and score_passes(page.get("score"))
            and isinstance(page.get("extracted_tokens"), int)
            and isinstance(page.get("serialized_tokens"), int)
            for page in warm_pages
        )
    )


def matrix_gate(rows):
    return len(rows) == 51 and all(row.get("compliant") is True for row in rows)


def cycle_gate(samples):
    if len(samples) != 201:
        return {"passed": False, "reason": "expected baseline plus 200 cycles"}
    baseline = samples[0]
    counts = [
        (sample["threads"], sample["processes"], sample["fds"]) for sample in samples
    ]
    return {
        "passed": all(count == counts[0] for count in counts),
        "baseline": baseline,
        "first": counts[0],
        "last": counts[-1],
        "samples": len(samples),
    }


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2) + "\n")


def compare(left, right):
    if len(left) != 3 or len(right) != 3 or None in left + right:
        return "n/a"
    left_median = statistics.median(left)
    right_median = statistics.median(right)
    if left_median == right_median:
        return "tie"
    if max(min(left), min(right)) <= min(max(left), max(right)) or abs(
        left_median - right_median
    ) <= max(max(left) - min(left), max(right) - min(right)):
        return "noise"
    return "loss" if left_median > right_median else "win"


def process_snapshot(pid):
    try:
        parent = psutil.Process(pid)
        parent_birth = parent.create_time()
        members = _snapshot_members(parent)
        if parent.create_time() != parent_birth:
            return None
        return {
            "complete": True,
            "processes": len(members),
            "pss_bytes": sum(member["pss_bytes"] for member in members),
            "members": members,
        }
    except (OSError, psutil.Error, ValueError, StopIteration):
        return None


def _snapshot_members(parent):
    processes = [parent, *parent.children(recursive=True)]
    members = []
    for process in processes:
        birth = process.create_time()
        smaps = Path(f"/proc/{process.pid}/smaps_rollup").read_text()
        pss_line = next(line for line in smaps.splitlines() if line.startswith("Pss:"))
        pss_bytes = int(pss_line.split()[1]) * 1024
        if not process.is_running() or process.create_time() != birth:
            raise psutil.NoSuchProcess(process.pid)
        members.append(
            {
                "pid": process.pid,
                "created_at": birth,
                "pss_bytes": pss_bytes,
            }
        )
    if len(members) != len(processes):
        raise psutil.NoSuchProcess(parent.pid)
    return members


def _child(case_id, base):
    case = next(case for case in cases() if case["id"] == case_id)
    url = base + ("/" if "framework" in case else "/" + case_id)
    network = []
    start = time.perf_counter_ns()
    with ExperimentalBrowser(
        NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        page = browser.fetch(url)
        cold_ms = (time.perf_counter_ns() - start) / 1_000_000
        network.extend(browser.network)
        scores = score(case, page, base)
        print(
            json.dumps(
                {
                    "phase": "cold",
                    "cold_ms": cold_ms,
                    "page": page,
                    "score": scores,
                    "network": list(browser.network),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        warm_ms = []
        warm_pages = []
        for _ in range(20):
            warm_start = time.perf_counter_ns()
            warm_page = browser.fetch(url)
            warm_pages.append(
                {
                    "success": warm_page["success"],
                    "page": warm_page,
                    "score": score(case, warm_page, base),
                    "extracted_tokens": warm_page["extracted_tokens"],
                    "serialized_tokens": warm_page["serialized_output"]["tokens"],
                }
            )
            warm_ms.append((time.perf_counter_ns() - warm_start) / 1_000_000)
            network.extend(browser.network[len(network) :])
    result = {
        "fixture": case_id,
        "cold_ms": cold_ms,
        "warm_ms": warm_ms,
        "warm_median_ms": statistics.median(warm_ms),
        "warm_pages": warm_pages,
        "page": page,
        "score": scores,
        "network": network,
    }
    print(json.dumps(result, ensure_ascii=False), flush=True)


def _cycle_child(case_id, base):
    case = next(case for case in cases() if case["id"] == case_id)
    url = base + "/" + case_id
    samples = []

    def sample():
        process = psutil.Process()
        try:
            fd_count = process.num_fds()
        except AttributeError:
            fd_count = len(os.listdir(f"/proc/{process.pid}/fd"))
        return {
            "threads": process.num_threads(),
            "processes": len(process.children(recursive=True)) + 1,
            "fds": fd_count,
        }

    samples.append(sample())
    for _ in range(200):
        with ExperimentalBrowser(
            NetworkPolicy(allow_networks=("127.0.0.1/32",))
        ) as browser:
            page = browser.fetch(url)
            assert page["success"]
        samples.append(sample())
    print(
        json.dumps({"fixture": case["id"], "samples": samples}),
        flush=True,
    )


def run_cycles(output):
    destination = Path(output).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    case_id = "forms-ssr"
    with fixture_servers() as base:
        command = [
            sys.executable,
            "-m",
            "experiments.engine_spike.m4_measure",
            "cycle",
            case_id,
            base,
        ]
        process = subprocess.run(
            command,
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    payload = json.loads(process.stdout.strip().splitlines()[-1])
    gate = cycle_gate(payload["samples"])
    result = {
        "returncode": process.returncode,
        "stderr": process.stderr[-2000:],
        "cycles": len(payload["samples"]) - 1,
        "samples": payload["samples"],
        "gate": gate,
    }
    write_json(destination / "cycles.json", result)
    print(
        json.dumps(
            {key: value for key, value in result.items() if key != "samples"}, indent=2
        )
    )


def run_ssrf(output):
    destination = Path(output).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    from experiments.engine_spike.test_network import origin

    result = {}
    with origin() as (base, requests):
        with ExperimentalBrowser(
            NetworkPolicy(allow_networks=("127.0.0.1/32",))
        ) as browser:
            page = browser.fetch(base + "/ok")
        result["positive_navigation"] = {
            "success": page["success"],
            "server_requests": list(requests),
        }
    with origin() as (base, requests):
        with ExperimentalBrowser(
            NetworkPolicy(allow_networks=("127.0.0.1/32",))
        ) as browser:
            browser.fetch(base + "/ok")
            browser.runtime.execute(
                "globalThis.redirectResult=null;fetch('/redirect').catch(e=>redirectResult=String(e))"
            )
            browser.runtime.drain()
            redirect = browser.runtime.execute("redirectResult")
            navigation_redirect_blocked = False
            try:
                browser.fetch(base + "/redirect")
            except Exception as exc:
                navigation_redirect_blocked = getattr(exc, "code", None) == "BLOCKED_DESTINATION"
        result["redirect"] = {
            "blocked": "BLOCKED_DESTINATION" in redirect,
            "navigation_blocked": navigation_redirect_blocked,
            "server_requests": list(requests),
        }
    result["passed"] = (
        result["positive_navigation"]["success"]
        and result["positive_navigation"]["server_requests"] == ["/ok"]
        and result["redirect"]["blocked"]
        and result["redirect"]["navigation_blocked"]
        and result["redirect"]["server_requests"] == ["/ok", "/redirect", "/redirect"]
    )
    write_json(destination / "ssrf.json", result)
    print(json.dumps(result, indent=2))


def measure_case(case_id, base):
    command = [
        sys.executable,
        "-m",
        "experiments.engine_spike.m4_measure",
        "child",
        case_id,
        base,
    ]
    start = time.perf_counter_ns()
    process = subprocess.Popen(
        command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    observations = []
    first_line = None
    cold_receipt_ns = None
    stdout_lines = []
    stderr_lines = []
    incomplete_sampling_count = 0
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ, "stdout")
    selector.register(process.stderr, selectors.EVENT_READ, "stderr")
    deadline = time.monotonic() + 180
    while selector.get_map() and time.monotonic() < deadline:
        for key, _ in selector.select(timeout=0.01):
            line = key.fileobj.readline()
            if not line:
                selector.unregister(key.fileobj)
                continue
            if key.data == "stdout":
                if first_line is None:
                    first_line = line
                    cold_receipt_ns = time.perf_counter_ns()
                else:
                    stdout_lines.append(line)
            else:
                stderr_lines.append(line)
        if process.poll() is None:
            snapshot = process_snapshot(process.pid)
            if snapshot is not None:
                observations.append(snapshot)
            else:
                incomplete_sampling_count += 1
    selector.close()
    timed_out = process.poll() is None
    if timed_out:
        process.kill()
    process.wait()
    stderr = "".join(stderr_lines)
    stdout = "".join(stdout_lines)
    elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000
    cold_latency_ms = (cold_receipt_ns - start) / 1_000_000 if cold_receipt_ns else None
    try:
        payload = json.loads(stdout.strip().splitlines()[-1])
        cold_event = json.loads(first_line) if first_line else {}
    except (ValueError, IndexError):
        payload = {"error": stderr[-2000:] or stdout[-2000:]}
        cold_event = {}
    peak = max(observations, key=lambda item: item["pss_bytes"], default=None)
    row = {
        "fixture": case_id,
        "returncode": process.returncode,
        "elapsed_ms": elapsed_ms,
        "sample_count": len(observations),
        "incomplete_sampling_count": incomplete_sampling_count,
        "process_samples": observations,
        "peak": peak,
        "peak_pss_bytes": peak["pss_bytes"] if peak else None,
        "processes": max((item["processes"] for item in observations), default=None),
        "stderr": stderr[-2000:],
        "timed_out": timed_out,
        **payload,
    }
    row["process_cold_ms"] = cold_latency_ms
    row["cold_event"] = cold_event
    row["child_fetch_ms"] = payload.get("cold_ms")
    row["latency_ms"] = cold_latency_ms
    row["compliant"] = compliant(row)
    return row


def run(output):
    destination = Path(output).resolve()
    destination.mkdir()
    rows = []
    registered = [case for case in cases() if case["id"] in TARGETS]
    input_hashes = {
        name: __import__("hashlib").sha256((ROOT / name).read_bytes()).hexdigest()
        for name in (
            "tests/compatibility/ground_truth.json",
            "tests/compatibility/held_out.json",
            "benchmarks/compatibility/fixtures.py",
            "benchmarks/compatibility/metrics.py",
            "experiments/engine_spike/arena.py",
            "experiments/engine_spike/dom.js",
            "experiments/engine_spike/runtime.py",
            "experiments/engine_spike/m4_measure.py",
        )
    }
    sys.path.insert(0, str(ROOT / "tests/compatibility"))
    from test_frameworks import server

    with ExitStack() as stack:
        common = stack.enter_context(fixture_servers())
        origins = {
            name: stack.enter_context(server(name))
            for name in ("react", "vue", "angular")
        }
        for round_number, case, index in schedule():
            base = origins.get(case.get("framework"), common)
            row = measure_case(case["id"], base)
            row.update({"round": round_number, "base": base, "index": index})
            rows.append(row)
            print(
                round_number,
                case["id"],
                "PASS" if row["compliant"] else "INVALID",
                flush=True,
            )
    (destination / "rows.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    )
    (destination / "verification.json").write_text(
        json.dumps(
            {
        "status": "PASS"
        if matrix_gate(rows)
                else "INCOMPLETE",
                "rows": len(rows),
                "rows_with_valid_pss": sum(row["peak"] is not None for row in rows),
                "rows_with_one_process": sum(row["processes"] == 1 for row in rows),
                "rows_with_tokenizer_result": sum(
                    bool((row.get("cold_event") or {}).get("page", {}).get("success"))
                    for row in rows
                ),
                "preserved_invalid_rows": sum(not row["compliant"] for row in rows),
            },
            indent=2,
        )
        + "\n"
    )
    summary = {
        "rows": len(rows),
        "compliant_rows": sum(row["compliant"] for row in rows),
        "input_sha256": input_hashes,
        "fixture_ids": [case["id"] for case in registered],
        "source_metadata": source_metadata(),
        "cold_median_ms": statistics.median(row["latency_ms"] for row in rows),
        "cold_range_ms": [
            min(row["latency_ms"] for row in rows),
            max(row["latency_ms"] for row in rows),
        ],
        "cold_under_300_ms": sum(
            row.get("latency_ms") is not None and row["latency_ms"] < 300
            for row in rows
        ),
        "pss_under_100_mib": sum(
            row.get("peak_pss_bytes") is not None
            and row["peak_pss_bytes"] < 100 * 2**20
            for row in rows
        ),
        "one_process_rows": sum(row.get("processes") == 1 for row in rows),
        "hidden_checks": sum(
            (row.get("cold_event") or {}).get("score", {}).get("prohibited_strings", 0)
            for row in rows
        ),
        "hidden_leaks": sum(
            len(
                (row.get("cold_event") or {}).get("score", {}).get("leaked_strings", [])
            )
            for row in rows
        ),
        "required_strings": sum(
            (row.get("cold_event") or {}).get("score", {}).get("expected_strings", 0)
            for row in rows
        ),
        "found_strings": sum(
            (row.get("cold_event") or {}).get("score", {}).get("found_strings", 0)
            for row in rows
        ),
        "expected_actions": sum(
            (row.get("cold_event") or {}).get("score", {}).get("expected_actions", 0)
            for row in rows
        ),
        "correct_actions": sum(
            (row.get("cold_event") or {}).get("score", {}).get("correct_actions", 0)
            for row in rows
        ),
    }
    write_json(destination / "summary.json", summary)
    per_fixture = {}
    for case_id in summary["fixture_ids"]:
        selected_rows = [row for row in rows if row["fixture"] == case_id]
        selected_rows.sort(key=lambda row: row["round"])
        cold = [row["latency_ms"] for row in selected_rows]
        warm = [row["warm_median_ms"] for row in selected_rows]
        pss = [row["peak_pss_bytes"] for row in selected_rows]
        processes = [row["processes"] for row in selected_rows]
        per_fixture[case_id] = {
            "cold_ms": round_spread(cold),
            "warm_ms": round_spread(warm),
            "peak_pss_bytes": round_spread(pss),
            "processes": round_spread(processes),
            "cold_vs_300ms": all(value is not None and value < 300 for value in cold),
            "pss_vs_100mib": all(
                value is not None and value < 100 * 2**20 for value in pss
            ),
            "process_count_one": all(value == 1 for value in processes),
        }
    write_json(destination / "per_fixture.json", per_fixture)
    quality = {}
    for case_id in summary["fixture_ids"]:
        case_rows = [row for row in rows if row["fixture"] == case_id]
        quality[case_id] = {
            "cold": [
                {
                    "round": row["round"],
                    "metrics": row.get("score"),
                    "token_count": row.get("page", {}).get("token_count"),
                }
                for row in case_rows
            ],
            "warm": [
                {"round": row["round"], "pages": row.get("warm_pages")}
                for row in case_rows
            ],
        }
    write_json(destination / "quality.json", quality)
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "child":
        _child(sys.argv[2], sys.argv[3])
    elif mode == "cycle":
        with fixture_servers() as base:
            _cycle_child(sys.argv[2], base)
    elif mode == "cycles":
        run_cycles(sys.argv[2])
    elif mode == "ssrf":
        run_ssrf(sys.argv[2])
    else:
        run(sys.argv[2])
