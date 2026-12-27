"""Registered M4 measurement helpers for the owned engine spike."""

import time

_MODULE_BOOT_NS = time.perf_counter_ns()

import json
import os
import selectors
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path

_IS_CHILD = __name__ == "__main__" and sys.argv[1:2] == ["child"]

if _IS_CHILD:
    from importlib.machinery import PathFinder
    from importlib.util import LazyLoader

    class OnDemand:
        @staticmethod
        def find_spec(fullname, path=None, target=None):
            if fullname not in {"psutil", "soupsieve", "charset_normalizer"}:
                return None
            spec = PathFinder.find_spec(fullname, path, target)
            if spec and spec.loader is not None:
                spec.loader = LazyLoader(spec.loader)
            return spec

    sys.meta_path.insert(0, OnDemand)

import psutil

if not _IS_CHILD:
    import statistics
    import subprocess

    from benchmarks.provenance import source_metadata

from aerobrowse.errors import AeroError
from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import cases, fixture_servers
from benchmarks.compatibility.metrics import parse_pss, score
from experiments.engine_spike.runtime import ExperimentalBrowser

if _IS_CHILD:
    sys.meta_path.remove(OnDemand)

_IMPORTS_DONE_NS = time.perf_counter_ns()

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
            and all(
                cell.get("matched") is True for cell in value.get("table_cells", [])
            )
            and all(
                state.get("matched") is True for state in value.get("action_states", [])
            )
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
        and row.get("sample_count", 0) == len(samples) > 0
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
    """Never replace a missing or malformed measurement with a later one."""
    try:
        parent = psutil.Process(pid)
        members = _snapshot_members(parent)
        if not parent.is_running():
            raise ProcessLookupError("Worker tree changed during observation")
        return {
            "complete": True,
            "processes": len(members),
            "pss_bytes": sum(member["pss_bytes"] for member in members),
            "members": members,
        }
    except (OSError, psutil.Error, ValueError) as exc:
        return {"complete": False, "reason": type(exc).__name__}


def _snapshot_members(parent):
    processes = [parent, *parent.children(recursive=True)]
    members = []
    for process in processes:
        birth = process.create_time()
        smaps = Path(f"/proc/{process.pid}/smaps_rollup").read_text()
        pss_bytes = parse_pss(smaps)
        if not process.is_running() or process.create_time() != birth:
            raise psutil.NoSuchProcess(process.pid)
        members.append(
            {
                "pid": process.pid,
                "created_at": birth,
                "pss_bytes": pss_bytes,
            }
        )
    if set(parent.children(recursive=True)) != set(processes[1:]):
        raise ProcessLookupError("Worker descendants changed during observation")
    return members


@contextmanager
def _profile_cold():
    """Time actual calls only inside the dedicated, single-use cold worker.

    Subtract nested intervals, including host fetches during script evaluation
    and tokenizer construction during pruning. Restore every hook before warm work.
    """
    from aerobrowse import pruner, tokens
    from experiments.engine_spike import runtime

    elapsed = {}
    active = None
    with ExitStack() as hooks:

        def watch(owner, name, phase, *, outer_only=False, once=False):
            original = vars(owner)[name]
            function = getattr(owner, name)
            elapsed[phase] = 0

            def timed(*args, **kwargs):
                nonlocal active
                if outer_only and active is not None:
                    return function(*args, **kwargs)
                if once:
                    setattr(owner, name, original)
                previous = active
                active = phase
                start = time.perf_counter_ns()
                try:
                    return function(*args, **kwargs)
                finally:
                    duration = time.perf_counter_ns() - start
                    active = previous
                    elapsed[phase] += duration
                    if previous is not None:
                        elapsed[previous] -= duration

            hooks.callback(setattr, owner, name, original)
            setattr(
                owner,
                name,
                staticmethod(timed) if isinstance(original, classmethod) else timed,
            )

        watch(runtime.SafeTransport, "request", "network_ms")
        watch(runtime.Arena, "parse", "html_parse_ms", outer_only=True)
        watch(runtime.Runtime, "__init__", "quickjs_init_ms")
        watch(runtime.Runtime, "execute", "javascript_ms", outer_only=True)
        watch(runtime.Runtime, "drain", "javascript_ms", outer_only=True)
        watch(runtime.Runtime, "serialize", "dom_serialize_ms")
        watch(runtime.Runtime, "diagnostics", "diagnostics_ms")
        watch(runtime.ExperimentalBrowser, "_load_dynamic_frames", "dynamic_frames_ms")
        watch(pruner.SemanticPruner, "prune", "pruning_ms")
        watch(pruner, "measure", "content_tokens_ms")
        watch(pruner, "measure_output", "output_tokens_ms")
        watch(runtime, "measure_output", "output_tokens_ms")
        # Observe the real first cache miss, without prewarming or moving it.
        if tokens.encoding.cache_info().currsize:
            raise RuntimeError("M4 requires a fresh tokenizer cache")
        watch(tokens, "encoding", "tokenizer_init_ms", once=True)
        yield elapsed


def _child(case_id, base):
    case = next(case for case in cases() if case["id"] == case_id)
    url = base + ("/" if "framework" in case else "/" + case_id)
    network = []
    start = time.perf_counter_ns()
    from aerobrowse.tokens import indexed_worker

    with (
        indexed_worker(),
        ExperimentalBrowser(NetworkPolicy(allow_networks=("127.0.0.1/32",))) as browser,
    ):
        with _profile_cold() as timings:
            fetch_start = time.perf_counter_ns()
            page = browser.fetch(url)
            fetched = time.perf_counter_ns()
        cold_ms = (fetched - start) / 1_000_000
        network.extend(browser.network)
        scores = score(case, page, base)
        timings["browser_other_ms"] = fetched - fetch_start - sum(timings.values())
        timings["imports_ms"] = _IMPORTS_DONE_NS - _MODULE_BOOT_NS
        timings["worker_setup_ms"] = fetch_start - _IMPORTS_DONE_NS
        event = {
            "phase": "cold",
            "cold_ms": cold_ms,
            "page": page,
            "score": scores,
            "network": list(browser.network),
            "module_start_ns": _MODULE_BOOT_NS,
            "fetched_ns": fetched,
            "profile_ms": {k: value / 1_000_000 for k, value in timings.items()},
        }
        event["emit_ns"] = time.perf_counter_ns()
        print(json.dumps(event, ensure_ascii=False), flush=True)
        import statistics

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
    # The final warm response must be sampled before /proc vanishes at exit.
    if "--sample-ack" in sys.argv[4:]:
        sys.stdin.buffer.read(1)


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
            except AeroError as exc:
                navigation_redirect_blocked = exc.code == "BLOCKED_DESTINATION"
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


def _breakdown(start, spawned, received, event):
    """Linux perf_counter_ns shares a monotonic timebase across processes."""
    if not event.get("profile_ms") or received is None:
        return {}
    breakdown = {
        "python_spawn_ms": (spawned - start) / 1_000_000,
        "interpreter_ms": (event["module_start_ns"] - spawned) / 1_000_000,
        **event["profile_ms"],
        "score_and_record_ms": (event["emit_ns"] - event["fetched_ns"]) / 1_000_000,
        "json_ipc_read_ms": (received - event["emit_ns"]) / 1_000_000,
    }
    residual_ms = (received - start) / 1_000_000 - sum(breakdown.values())
    breakdown["stage_residual_ms"] = 0.0 if abs(residual_ms) <= 1e-6 else residual_ms
    return breakdown


def measure_case(case_id, base):
    command = [
        sys.executable,
        "-m",
        "experiments.engine_spike.m4_measure",
        "child",
        case_id,
        base,
        "--sample-ack",
    ]
    observations, failures, stdout_lines, stderr_lines = [], [], [], []
    cold_receipt_ns = None
    final_sample_taken = False
    start = time.perf_counter_ns()
    with subprocess.Popen(
        command,
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        spawned = time.perf_counter_ns()
        next_sample = spawned
        deadline = spawned + 180_000_000_000
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ, "stdout")
            selector.register(process.stderr, selectors.EVENT_READ, "stderr")
            buffers = {"stdout": bytearray(), "stderr": bytearray()}
            while selector.get_map() and time.perf_counter_ns() < deadline:
                now = time.perf_counter_ns()
                due = deadline if final_sample_taken else next_sample
                for key, _ in selector.select(max(0, due - now) / 1e9):
                    block = os.read(key.fd, 65536)
                    if not block:
                        selector.unregister(key.fileobj)
                        continue
                    buffer = buffers[key.data]
                    buffer.extend(block)
                    while b"\n" in buffer:
                        end = buffer.index(b"\n") + 1
                        if key.data == "stdout" and not stdout_lines:
                            cold_receipt_ns = time.perf_counter_ns()
                        lines = stdout_lines if key.data == "stdout" else stderr_lines
                        lines.append(bytes(buffer[:end]))
                        del buffer[:end]
                now = time.perf_counter_ns()
                final = len(stdout_lines) >= 2
                if not final_sample_taken and (now >= next_sample or final):
                    sample = process_snapshot(process.pid)
                    sample["elapsed_ms"] = (now - start) / 1_000_000
                    sample["phase"] = (
                        "final" if final else "warm" if cold_receipt_ns else "cold"
                    )
                    if sample["complete"]:
                        observations.append(sample)
                    else:
                        failures.append(sample)
                    next_sample = now + 10_000_000
                    if final:
                        final_sample_taken = True
                        process.stdin.close()
        try:
            process.wait(timeout=max(0, deadline - time.perf_counter_ns()) / 1e9)
            timed_out = False
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            timed_out = True
    if not final_sample_taken:
        failures.append(
            {"complete": False, "phase": "final", "reason": "MissingFinalResponse"}
        )
    stderr = (b"".join(stderr_lines) + buffers["stderr"]).decode("utf-8", "replace")
    elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000
    cold_latency_ms = (cold_receipt_ns - start) / 1_000_000 if cold_receipt_ns else None
    try:
        cold_event = json.loads(stdout_lines[0])
    except (ValueError, IndexError):
        cold_event = {}
    try:
        payload = json.loads(stdout_lines[1])
    except (ValueError, IndexError):
        payload = {"error": stderr[-2000:] or "Missing or malformed final response"}
    peak = max(observations, key=lambda item: item["pss_bytes"], default=None)
    valid_pss = bool(observations) and not failures
    row = {
        "fixture": case_id,
        "returncode": process.returncode,
        "elapsed_ms": elapsed_ms,
        "sample_count": len(observations),
        "incomplete_sampling_count": len(failures),
        "sampling_failures": failures,
        "process_samples": observations,
        "peak": peak,
        "peak_pss_bytes": peak["pss_bytes"] if valid_pss else None,
        "processes": max((item["processes"] for item in observations), default=None),
        "stderr": stderr[-2000:],
        "timed_out": timed_out,
        "process_cold_ms": cold_latency_ms,
        "cold_event": cold_event,
        "cold_profile": _breakdown(start, spawned, cold_receipt_ns, cold_event),
        "child_fetch_ms": cold_event.get("cold_ms"),
        "latency_ms": cold_latency_ms,
        **payload,
    }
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
                "status": "PASS" if matrix_gate(rows) else "INCOMPLETE",
                "rows": len(rows),
                "rows_with_valid_pss": sum(
                    row["peak_pss_bytes"] is not None for row in rows
                ),
                "incomplete_sampling_rows": sum(
                    bool(row["incomplete_sampling_count"]) for row in rows
                ),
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
    cold_values = [row["latency_ms"] for row in rows]
    profiles = [row["cold_profile"] for row in rows]
    summary = {
        "rows": len(rows),
        "compliant_rows": sum(row["compliant"] for row in rows),
        "input_sha256": input_hashes,
        "fixture_ids": [case["id"] for case in registered],
        "source_metadata": source_metadata(),
        "cold_median_ms": statistics.median(cold_values)
        if None not in cold_values
        else None,
        "cold_range_ms": [min(cold_values), max(cold_values)]
        if None not in cold_values
        else None,
        "phase_medians_ms": {
            phase: statistics.median(profile[phase] for profile in profiles)
            for phase in profiles[0]
            if all(phase in profile for profile in profiles)
        },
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
        warm = [row.get("warm_median_ms") for row in selected_rows]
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
