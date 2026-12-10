"""Same-fixture, cold-process comparison of AeroBrowse Fidelity and Obscura."""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import psutil
import tiktoken

from aerobrowse.benchmark import write_receipt
from benchmarks.controlled import CASES as BASE_CASES
from benchmarks.controlled import EXPECTED as BASE_EXPECTED

FIXTURES = {
    **BASE_CASES,
    "nested_list": (
        "<main><h1>List fixture</h1><ul><li>Parent item"
        "<ul><li>Nested child marker</li></ul></li></ul></main>"
    ),
    "iframe": (
        "<main><h1>Outer document marker</h1>"
        '<iframe srcdoc="&lt;h2&gt;Iframe child marker&lt;/h2&gt;'
        '&lt;p&gt;Frame body marker&lt;/p&gt;"></iframe></main>'
    ),
    "javascript_app": (
        '<main><div id="root">Loading</div>'
        "<script>document.getElementById('root').textContent="
        "'Hydrated ' + 'content marker';</script></main>"
    ),
}
EXPECTED = {
    **BASE_EXPECTED,
    "nested_list": ("List fixture", "Parent item", "Nested child marker"),
    "iframe": ("Outer document marker", "Iframe child marker", "Frame body marker"),
    "javascript_app": ("Hydrated content marker",),
}


def marker_metrics(markdown: str, expected: tuple[str, ...]) -> dict[str, Any]:
    normalized = markdown.casefold()
    retained = [marker for marker in expected if marker.casefold() in normalized]
    return {
        "required_markers": list(expected),
        "retained_markers": retained,
        "marker_recall": round(len(retained) / len(expected), 4) if expected else None,
    }


def run_process(command: list[str], timeout: int) -> dict[str, Any]:
    started = time.perf_counter()
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
    )
    peak_rss = 0
    rss_sample_count = 0

    def sample_memory_once() -> None:
        nonlocal peak_rss, rss_sample_count
        try:
            root = psutil.Process(process.pid)
            total = root.memory_info().rss
            for child in root.children(recursive=True):
                try:
                    total += child.memory_info().rss
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            peak_rss = max(peak_rss, total)
            rss_sample_count += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    def sample_memory() -> None:
        while process.poll() is None:
            sample_memory_once()
            time.sleep(0.005)

    # Capture immediately: short-lived native processes can exit before a
    # separately scheduled sampler thread gets its first timeslice.
    sample_memory_once()
    sampler = threading.Thread(target=sample_memory, daemon=True)
    sampler.start()
    timed_out = False
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        stdout, stderr = process.communicate()
    sampler.join(timeout=2)
    return {
        "command": command,
        "return_code": process.returncode,
        "timed_out": timed_out,
        "wall_ms": round((time.perf_counter() - started) * 1000, 3),
        "peak_sampled_process_tree_rss_bytes": peak_rss or None,
        "rss_sample_count": rss_sample_count,
        "stdout": stdout,
        "stderr": stderr[-2000:],
    }


def full_document(name: str, html: str) -> str:
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        f"<title>{name}</title></head><body>{html}</body></html>"
    )


def start_fixture_server() -> tuple[ThreadingHTTPServer, threading.Thread]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            name = self.path.split("?", 1)[0].strip("/") or "documentation"
            if name not in FIXTURES:
                self.send_error(404)
                return
            body = full_document(name, FIXTURES[name]).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def parse_output(
    engine: str, sample: dict[str, Any]
) -> tuple[bool, str, dict[str, Any]]:
    metadata: dict[str, Any] = {}
    if engine == "aerobrowse":
        try:
            metadata = json.loads(sample["stdout"])
        except json.JSONDecodeError:
            metadata = {}
        markdown = str(metadata.get("markdown") or "")
        success = sample["return_code"] == 0 and metadata.get("success") is True
    else:
        markdown = sample["stdout"]
        success = sample["return_code"] == 0 and not sample["timed_out"]
    return success, markdown, metadata


def summarize(samples: list[dict[str, Any]]) -> dict[str, Any]:
    successful = [sample for sample in samples if sample["success"]]
    rss_values = [
        sample["peak_sampled_process_tree_rss_bytes"]
        for sample in successful
        if sample["peak_sampled_process_tree_rss_bytes"] is not None
    ]
    if not successful:
        return {
            "successful_runs": 0,
            "total_runs": len(samples),
            "median_cold_wall_ms": None,
            "median_peak_rss_bytes": None,
            "median_output_tokens": None,
            "marker_recall": None,
        }
    return {
        "successful_runs": len(successful),
        "total_runs": len(samples),
        "median_cold_wall_ms": round(
            statistics.median(sample["wall_ms"] for sample in successful), 3
        ),
        "median_peak_rss_bytes": (
            round(statistics.median(rss_values)) if rss_values else None
        ),
        "median_output_tokens": round(
            statistics.median(sample["output_tokens"] for sample in successful), 2
        ),
        "marker_recall": round(
            statistics.median(sample["marker_recall"] for sample in successful), 4
        ),
        "median_rss_sample_count": round(
            statistics.median(sample["rss_sample_count"] for sample in successful), 1
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--obscura-binary", required=True)
    parser.add_argument("--obscura-commit", required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument(
        "--output",
        default=(
            "evidence/obscura-head-to-head-"
            f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}.json"
        ),
    )
    args = parser.parse_args()
    if args.repeats < 1 or args.timeout < 1:
        raise SystemExit("--repeats and --timeout must be positive")

    binary = Path(args.obscura_binary).resolve()
    if not binary.is_file():
        raise SystemExit(f"Obscura binary not found: {binary}")

    encoding = tiktoken.get_encoding("cl100k_base")
    version = subprocess.run(
        [str(binary), "--version"], capture_output=True, text=True, check=False
    )
    server, thread = start_fixture_server()
    base_url = f"http://127.0.0.1:{server.server_port}"
    raw_samples: list[dict[str, Any]] = []
    summary: dict[str, dict[str, Any]] = {}
    try:
        for engine in ("aerobrowse", "obscura"):
            summary[engine] = {}
            for fixture, html in FIXTURES.items():
                source_tokens = len(
                    encoding.encode(full_document(fixture, html), disallowed_special=())
                )
                fixture_samples: list[dict[str, Any]] = []
                for repeat in range(args.repeats):
                    url = f"{base_url}/{fixture}"
                    if engine == "aerobrowse":
                        command = [
                            sys.executable,
                            "-m",
                            "benchmarks.aerobrowse_worker",
                            url,
                        ]
                    else:
                        command = [
                            str(binary),
                            "fetch",
                            url,
                            "--dump",
                            "markdown",
                            "--wait-until",
                            "domcontentloaded",
                            "--wait",
                            "0",
                            "--timeout",
                            "20",
                            "--allow-private-network",
                            "--quiet",
                        ]
                    process_sample = run_process(command, args.timeout)
                    success, markdown, metadata = parse_output(engine, process_sample)
                    output_tokens = len(
                        encoding.encode(markdown, disallowed_special=())
                    )
                    quality = marker_metrics(markdown, EXPECTED[fixture])
                    sample = {
                        "engine": engine,
                        "fixture": fixture,
                        "repeat": repeat + 1,
                        "temperature": "cold_process_start",
                        "success": success,
                        "return_code": process_sample["return_code"],
                        "timed_out": process_sample["timed_out"],
                        "wall_ms": process_sample["wall_ms"],
                        "peak_sampled_process_tree_rss_bytes": process_sample[
                            "peak_sampled_process_tree_rss_bytes"
                        ],
                        "rss_sample_count": process_sample["rss_sample_count"],
                        "source_html_tokens": source_tokens,
                        "output_tokens": output_tokens,
                        "token_reduction_pct": round(
                            (source_tokens - output_tokens) / source_tokens * 100, 4
                        )
                        if source_tokens
                        else None,
                        **quality,
                        "output_bytes": len(markdown.encode("utf-8")),
                        "aerobrowse_reported_original_tokens": metadata.get(
                            "original_tokens"
                        ),
                        "aerobrowse_reported_extracted_tokens": metadata.get(
                            "extracted_tokens"
                        ),
                        "error": process_sample["stderr"] if not success else None,
                    }
                    fixture_samples.append(sample)
                    raw_samples.append(sample)
                summary[engine][fixture] = summarize(fixture_samples)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

    try:
        aero_revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        aero_revision = "unavailable"

    receipt = {
        "schema_version": 1,
        "created_at": datetime.now(UTC).isoformat(),
        "source_revisions": {
            "aerobrowse": aero_revision,
            "obscura": args.obscura_commit,
        },
        "versions": {
            "python": platform.python_version(),
            "obscura_cli": version.stdout.strip() or version.stderr.strip(),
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
            "process_model": "fresh process for every sample; cold startup only",
            "network": "local loopback fixture server; no third-party websites",
            "aerobrowse": "Fidelity with explicit 127.0.0.1/32 broker allowlist",
            "obscura": "native CLI fetch --dump markdown --allow-private-network; render feature enabled",
            "obscura_build_features": ["render"],
            "latency": "wall time includes process startup, navigation and extraction",
            "memory": "5 ms best-effort sampled aggregate process-tree RSS; immediate first sample and per-run sample counts retained; not exact peak",
            "quality": "case-insensitive exact marker recall against fixture ground truth",
            "token_count": "same tiktoken cl100k_base encoding for both outputs",
            "limitations": [
                "Synthetic fixtures do not establish real-site compatibility",
                "No warm persistent-process measurements in this first harness",
                "No click/fill, screenshot, authentication, proxy or concurrency measurements",
                "Marker recall is a fixture contract, not a semantic quality metric",
                "AeroBrowse is measured in Fidelity mode; Turbo is not included",
            ],
        },
        "summary": summary,
        "samples": raw_samples,
    }
    destination = write_receipt(args.output, receipt)
    failures = [sample for sample in raw_samples if not sample["success"]]
    print(json.dumps({"receipt": str(destination), "failures": len(failures)}))
    if failures:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
