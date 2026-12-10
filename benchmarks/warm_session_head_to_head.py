"""Persistent-session warm benchmark: AeroBrowse Fidelity vs Obscura MCP."""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import queue
import statistics
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil
import tiktoken

from aerobrowse.benchmark import write_receipt
from benchmarks.obscura_head_to_head import (
    EXPECTED,
    FIXTURES,
    full_document,
    marker_metrics,
    start_fixture_server,
)

OBSCURA_COMMIT = "d8031bb2e7cc469ce71f43bcc6a8384bfd12518b"


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
    return ordered[index]


class JsonLineProcess:
    def __init__(self, command: list[str], env: dict[str, str] | None = None):
        child_env = os.environ.copy()
        if env:
            child_env.update(env)
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=child_env,
        )
        self.lines: queue.Queue[str | None] = queue.Queue()
        self.stderr_tail: deque[str] = deque(maxlen=80)
        self._stop_sampler = threading.Event()
        self._peak_rss = 0
        self._rss_samples = 0
        self._reader = threading.Thread(target=self._read_stdout, daemon=True)
        self._stderr_reader = threading.Thread(target=self._read_stderr, daemon=True)
        self._sampler = threading.Thread(target=self._sample_memory, daemon=True)
        self._reader.start()
        self._stderr_reader.start()
        self._sampler.start()

    def _read_stdout(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def _read_stderr(self) -> None:
        assert self.process.stderr is not None
        for line in self.process.stderr:
            self.stderr_tail.append(line.rstrip())

    def _sample_memory(self) -> None:
        while not self._stop_sampler.is_set():
            self._sample_memory_once()
            self._stop_sampler.wait(0.005)

    def _sample_memory_once(self) -> None:
        try:
            root = psutil.Process(self.process.pid)
            total = root.memory_info().rss
            for child in root.children(recursive=True):
                try:
                    total += child.memory_info().rss
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            self._peak_rss = max(self._peak_rss, total)
            self._rss_samples += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return

    def read_json(self, timeout: float) -> dict[str, Any]:
        try:
            line = self.lines.get(timeout=timeout)
        except queue.Empty as exc:
            raise TimeoutError(
                f"Timed out waiting for {self.process.args!r}; "
                f"stderr={list(self.stderr_tail)[-10:]}"
            ) from exc
        if line is None:
            raise RuntimeError(
                f"Process exited with code {self.process.poll()}; "
                f"stderr={list(self.stderr_tail)[-20:]}"
            )
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"Invalid JSON line from worker: {line[:500]!r}"
            ) from exc
        if not isinstance(value, dict):
            raise TypeError("Worker response must be a JSON object")
        return value

    def send(self, value: dict[str, Any]) -> None:
        if self.process.stdin is None:
            raise RuntimeError("Worker stdin is closed")
        self.process.stdin.write(json.dumps(value, ensure_ascii=False) + "\n")
        self.process.stdin.flush()

    def request(self, value: dict[str, Any], timeout: float = 60) -> dict[str, Any]:
        self.send(value)
        return self.read_json(timeout)

    def memory_receipt(self) -> dict[str, int | None]:
        self._sample_memory_once()
        return {
            "peak_sampled_process_tree_rss_bytes": self._peak_rss or None,
            "rss_sample_count": self._rss_samples,
        }

    def close(self) -> None:
        self._stop_sampler.set()
        self._sampler.join(timeout=2)
        if self.process.stdin and not self.process.stdin.closed:
            self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)


class AeroBrowseClient:
    def __init__(
        self, worker: JsonLineProcess, process_ready_ms: float, mode: str
    ):
        self.worker = worker
        self.process_ready_ms = process_ready_ms
        self.mode = mode

    @classmethod
    def start(cls, mode: str) -> AeroBrowseClient:
        started = time.perf_counter()
        worker = JsonLineProcess(
            [sys.executable, "-m", "benchmarks.aerobrowse_warm_worker", mode]
        )
        ready = worker.read_json(timeout=30)
        if ready.get("ready") is not True:
            worker.close()
            raise RuntimeError(f"AeroBrowse worker failed to become ready: {ready}")
        return cls(worker, (time.perf_counter() - started) * 1000, mode)

    def fetch(self, url: str, timeout: float = 60) -> dict[str, Any]:
        started = time.perf_counter()
        result = self.worker.request({"cmd": "fetch", "url": url}, timeout)
        total_ms = (time.perf_counter() - started) * 1000
        markdown = str(result.get("markdown") or "")
        timings = result.get("timings") or {}
        return {
            "success": result.get("success") is True,
            "markdown": markdown,
            "total_ms": total_ms,
            "active_engine": result.get("engine"),
            "navigation_ms": timings.get("navigation_ms"),
            "extraction_ms": timings.get("snapshot_ms"),
            "browser_setup_ms": timings.get("browser_setup_ms"),
            "engine_elapsed_ms": timings.get("total_ms", result.get("elapsed_ms")),
            "engine_timings": result.get("timings"),
            "error": result.get("error"),
        }

    def close(self) -> None:
        self.worker.close()


class ObscuraMcpClient:
    def __init__(self, worker: JsonLineProcess, process_ready_ms: float):
        self.worker = worker
        self.process_ready_ms = process_ready_ms
        self._next_id = 2

    @classmethod
    def start(cls, binary: Path) -> ObscuraMcpClient:
        started = time.perf_counter()
        worker = JsonLineProcess(
            [str(binary), "--allow-private-network", "mcp", "--slim"]
        )
        response = worker.request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "aerobrowse-warm-benchmark", "version": "1"},
                },
            },
            timeout=30,
        )
        if "error" in response or "result" not in response:
            worker.close()
            raise RuntimeError(f"Obscura MCP initialize failed: {response}")
        worker.send(
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}
        )
        return cls(worker, (time.perf_counter() - started) * 1000)

    def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        request_id = self._next_id
        self._next_id += 1
        response = self.worker.request(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        )
        if "error" in response:
            raise RuntimeError(f"Obscura MCP error: {response['error']}")
        result = response.get("result") or {}
        if result.get("isError"):
            raise RuntimeError(str(result.get("content") or "Obscura tool failed"))
        content = result.get("content") or []
        text_blocks = [
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        return "\n".join(text_blocks)

    def fetch(self, url: str) -> dict[str, Any]:
        started = time.perf_counter()
        navigation_start = time.perf_counter()
        navigation_text = self.call_tool(
            "browser_navigate", {"url": url, "waitUntil": "domcontentloaded"}
        )
        navigation_ms = (time.perf_counter() - navigation_start) * 1000
        if navigation_text.startswith("Error:"):
            raise RuntimeError(navigation_text)
        extraction_start = time.perf_counter()
        markdown = self.call_tool("browser_markdown", {"max_chars": 100000})
        extraction_ms = (time.perf_counter() - extraction_start) * 1000
        return {
            "success": True,
            "markdown": markdown,
            "total_ms": (time.perf_counter() - started) * 1000,
            "navigation_ms": navigation_ms,
            "extraction_ms": extraction_ms,
            "browser_setup_ms": None,
            "engine_timings": None,
            "active_engine": "obscura-native",
            "engine_elapsed_ms": (time.perf_counter() - started) * 1000,
        }

    def close(self) -> None:
        try:
            self.call_tool("browser_close", {})
        except (OSError, RuntimeError, TimeoutError) as exc:
            self.worker.stderr_tail.append(f"browser_close failed: {exc}")
        finally:
            self.worker.close()


def summarize(samples: list[dict[str, Any]]) -> dict[str, Any]:
    successful = [sample for sample in samples if sample["success"]]
    if not successful:
        return {
            "successful_runs": 0,
            "total_runs": len(samples),
            "median_warm_request_ms": None,
            "p95_warm_request_ms": None,
            "median_navigation_ms": None,
            "median_extraction_ms": None,
            "marker_recall": None,
            "median_output_tokens": None,
        }
    values = [float(sample["warm_request_ms"]) for sample in successful]
    navigation = [
        float(sample["navigation_ms"])
        for sample in successful
        if sample["navigation_ms"] is not None
    ]
    extraction = [
        float(sample["extraction_ms"])
        for sample in successful
        if sample["extraction_ms"] is not None
    ]
    engine_elapsed = [
        float(sample["engine_elapsed_ms"])
        for sample in successful
        if sample.get("engine_elapsed_ms") is not None
    ]
    browser_setup = [
        float(sample["browser_setup_ms"])
        for sample in successful
        if sample.get("browser_setup_ms") is not None
    ]
    active_engines = {
        name: sum(
            str(sample.get("active_engine") or "unknown") == name
            for sample in successful
        )
        for name in sorted(
            {str(sample.get("active_engine") or "unknown") for sample in successful}
        )
    }
    return {
        "successful_runs": len(successful),
        "total_runs": len(samples),
        "median_warm_request_ms": round(statistics.median(values), 3),
        "p95_warm_request_ms": round(percentile(values, 0.95) or 0, 3),
        "median_engine_elapsed_ms": (
            round(statistics.median(engine_elapsed), 3) if engine_elapsed else None
        ),
        "median_navigation_ms": (
            round(statistics.median(navigation), 3) if navigation else None
        ),
        "navigation_timing_samples": len(navigation),
        "median_extraction_ms": (
            round(statistics.median(extraction), 3) if extraction else None
        ),
        "extraction_timing_samples": len(extraction),
        "first_browser_setup_ms": browser_setup[0] if browser_setup else None,
        "active_engine_counts": active_engines,
        "median_output_tokens": round(
            statistics.median(sample["output_tokens"] for sample in successful), 2
        ),
        "mean_marker_recall": round(
            statistics.mean(sample["marker_recall"] for sample in successful), 4
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--obscura-binary", required=True)
    parser.add_argument("--obscura-commit", default=OBSCURA_COMMIT)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument(
        "--output",
        default=(
            "evidence/warm-session-head-to-head-"
            f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}.json"
        ),
    )
    args = parser.parse_args()
    if args.repeats < 1 or args.timeout < 1:
        raise SystemExit("--repeats and --timeout must be positive")
    if args.obscura_commit != OBSCURA_COMMIT:
        raise SystemExit(f"This run must use pinned Obscura commit {OBSCURA_COMMIT}")
    binary = Path(args.obscura_binary).resolve()
    if not binary.is_file():
        raise SystemExit(f"Obscura binary not found: {binary}")

    encoding = tiktoken.get_encoding("cl100k_base")
    server, server_thread = start_fixture_server()
    base_url = f"http://127.0.0.1:{server.server_port}"
    clients: dict[str, Any] = {}
    raw_samples: list[dict[str, Any]] = []
    warmup: dict[str, list[dict[str, Any]]] = {}
    try:
        clients["aerobrowse_fidelity"] = AeroBrowseClient.start("fidelity")
        clients["aerobrowse_auto"] = AeroBrowseClient.start("auto")
        clients["obscura"] = ObscuraMcpClient.start(binary)

        warmup_fixtures = {
            "aerobrowse_fidelity": ("documentation", "javascript_app"),
            "aerobrowse_auto": ("documentation", "news"),
            "obscura": ("documentation", "javascript_app"),
        }
        for engine, fixtures in warmup_fixtures.items():
            warmup[engine] = []
            for fixture in fixtures:
                result = clients[engine].fetch(f"{base_url}/{fixture}")
                if (
                    engine == "aerobrowse_auto"
                    and result.get("active_engine") != "turbo"
                ):
                    raise RuntimeError(
                        f"Auto warm-up should stay on Turbo for {fixture}: {result}"
                    )
                warmup[engine].append(
                    {
                        "fixture": fixture,
                        "success": result["success"],
                        "wall_ms": round(result["total_ms"], 3),
                        "browser_setup_ms": result.get("browser_setup_ms"),
                        "active_engine": result.get("active_engine"),
                        "engine_timings": result.get("engine_timings"),
                        "error": result.get("error"),
                    }
                )
                if not result["success"]:
                    raise RuntimeError(
                        f"{engine} warmup failed for {fixture}: {result}"
                    )

        engine_order = (
            "aerobrowse_auto",
            "aerobrowse_fidelity",
            "obscura",
        )
        for fixture, html in FIXTURES.items():
            source_tokens = len(
                encoding.encode(full_document(fixture, html), disallowed_special=())
            )
            for repeat in range(args.repeats):
                order = (
                    engine_order
                    if (repeat + list(FIXTURES).index(fixture)) % 2 == 0
                    else tuple(reversed(engine_order))
                )
                for engine in order:
                    started = time.perf_counter()
                    try:
                        result = clients[engine].fetch(f"{base_url}/{fixture}")
                        success = result["success"]
                        markdown = result["markdown"]
                        error = result.get("error")
                        if (
                            engine == "aerobrowse_auto"
                            and fixture == "javascript_app"
                            and success
                            and result.get("active_engine") != "fidelity"
                        ):
                            raise RuntimeError(
                                "Auto mode did not escalate the JavaScript fixture to Fidelity"
                            )
                    except (
                        KeyError,
                        OSError,
                        RuntimeError,
                        TimeoutError,
                        TypeError,
                        ValueError,
                    ) as exc:
                        success = False
                        markdown = ""
                        error = f"{type(exc).__name__}: {exc}"
                        result = {
                            "total_ms": (time.perf_counter() - started) * 1000,
                            "navigation_ms": None,
                            "extraction_ms": None,
                            "browser_setup_ms": None,
                            "engine_timings": None,
                            "active_engine": None,
                            "engine_elapsed_ms": None,
                        }
                    quality = marker_metrics(markdown, EXPECTED[fixture])
                    output_tokens = len(
                        encoding.encode(markdown, disallowed_special=())
                    )
                    raw_samples.append(
                        {
                            "engine": engine,
                            "fixture": fixture,
                            "repeat": repeat + 1,
                            "success": success,
                            "warm_request_ms": round(
                                (time.perf_counter() - started) * 1000, 3
                            ),
                            "navigation_ms": (
                                round(result["navigation_ms"], 3)
                                if result.get("navigation_ms") is not None
                                else None
                            ),
                            "extraction_ms": (
                                round(result["extraction_ms"], 3)
                                if result.get("extraction_ms") is not None
                                else None
                            ),
                            "browser_setup_ms": result.get("browser_setup_ms"),
                            "active_engine": result.get("active_engine"),
                            "engine_elapsed_ms": result.get("engine_elapsed_ms"),
                            "engine_timings": result.get("engine_timings"),
                            "source_html_tokens": source_tokens,
                            "output_tokens": output_tokens,
                            "token_reduction_pct": round(
                                (source_tokens - output_tokens) / source_tokens * 100,
                                4,
                            )
                            if source_tokens
                            else None,
                            **quality,
                            "error": error,
                        }
                    )
    finally:
        for client in clients.values():
            client.close()
        server.shutdown()
        server.server_close()
        server_thread.join()

    summary: dict[str, Any] = {}
    for engine in ("aerobrowse_auto", "aerobrowse_fidelity", "obscura"):
        engine_samples = [
            sample for sample in raw_samples if sample["engine"] == engine
        ]
        summary[engine] = {
            "overall": summarize(engine_samples),
            "by_fixture": {
                fixture: summarize(
                    [
                        sample
                        for sample in engine_samples
                        if sample["fixture"] == fixture
                    ]
                )
                for fixture in FIXTURES
            },
            "process_ready_ms": round(clients[engine].process_ready_ms, 3),
            "warmup": warmup[engine],
            "process_memory": clients[engine].worker.memory_receipt(),
        }

    try:
        aerobrowse_revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        aerobrowse_revision = "unavailable"

    receipt = {
        "schema_version": 1,
        "created_at": datetime.now(UTC).isoformat(),
        "source_revisions": {
            "aerobrowse": aerobrowse_revision,
            "obscura": args.obscura_commit,
        },
        "versions": {
            "python": platform.python_version(),
            "tiktoken": getattr(tiktoken, "__version__", "unknown"),
            "token_encoding": "cl100k_base",
        },
        "environment": {
            "platform": platform.platform(),
            "cpu_count": psutil.cpu_count(logical=True),
            "memory_total_bytes": psutil.virtual_memory().total,
        },
        "methodology": {
            "fixtures": list(FIXTURES),
            "repeats_per_engine_per_fixture": args.repeats,
            "warmup_requests_per_engine": {
                "aerobrowse_fidelity": 2,
                "aerobrowse_auto": 2,
                "obscura": 2,
            },
            "process_model": "one long-lived process per mode; repeated sequential requests",
            "aerobrowse_runtime": "Fidelity: Python + Playwright + isolated Chromium + host broker; Auto: Turbo HTTP with Fidelity escalation when required",
            "obscura_runtime": "native Rust/V8 Obscura MCP stdio server",
            "network": "loopback fixture server only",
            "latency": "warm request includes navigation plus Markdown extraction; process startup and first navigation are recorded separately",
            "memory": "5 ms best-effort sampled aggregate process-tree RSS for the lifetime of each worker; not an exact peak",
            "quality": "case-insensitive exact marker recall against fixture ground truth",
            "token_count": "same tiktoken cl100k_base encoding for both outputs",
            "security_scope": "AeroBrowse retains its user/network namespace and host broker; Obscura is explicitly allowed to reach only the local fixture server in this controlled benchmark. This is not a security-parity test.",
            "limitations": [
                "Synthetic fixtures do not establish real-site compatibility",
                "One active page per engine; no concurrency or multi-tab throughput",
                "Obscura MCP adds a two-call navigate/markdown round trip; this is the agent-facing operation being measured",
                "AeroBrowse Fidelity reports browser setup, navigation and snapshot timings; Turbo does not expose a separate navigation/extraction split",
                "Auto mode warms on static Turbo pages; its first JavaScript-app navigation is measured as the first Fidelity escalation",
                "The engines have different browser architectures and security boundaries",
                "No clicks, forms, authentication, proxies or live third-party websites",
                "Marker recall is a fixture contract, not semantic quality",
            ],
        },
        "summary": summary,
        "samples": raw_samples,
    }
    destination = write_receipt(args.output, receipt)
    failures = [sample for sample in raw_samples if not sample["success"]]
    print(json.dumps({"receipt": str(destination), "failures": len(failures)}))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
