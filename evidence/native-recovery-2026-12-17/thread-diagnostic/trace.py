"""Run a shortened native lifecycle diagnostic with Linux thread identities."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import sys
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[3]
SOURCE_FILES = (
    "benchmarks/phase2/native_memory.py",
    "benchmarks/phase2/memory_gate.py",
    "benchmarks/phase2/run.py",
    "benchmarks/phase2/soak.py",
    "benchmarks/phase2/allocation_profile.py",
    "benchmarks/compatibility/native.py",
    "benchmarks/compatibility/fixtures.py",
    "benchmarks/compatibility/metrics.py",
    "benchmarks/head_to_head/runner.py",
    "scripts/run-portable-linux.sh",
    "aerobrowse/token_data/manifest.json",
    "aerobrowse/token_data/cl100k_base.tiktoken.gz",
)


def read_thread_details(
    process_id: int, proc_root: Path = Path("/proc")
) -> tuple[list[dict[str, int | str]], bool]:
    """Read Linux TIDs and names, marking snapshots with process-exit races."""
    tasks = proc_root / str(process_id) / "task"
    details = []
    try:
        task_paths = sorted(tasks.iterdir(), key=lambda path: int(path.name))
    except (FileNotFoundError, PermissionError):
        return details, False

    complete = True
    for task in task_paths:
        try:
            details.append(
                {
                    "tid": int(task.name),
                    "name": (task / "comm").read_text(encoding="utf-8").strip(),
                }
            )
        except (FileNotFoundError, PermissionError, ValueError):
            complete = False
    return details, complete


def build_source_manifest(source_root: Path) -> dict:
    """Hash the minimal benchmark and tokenizer inputs used by this diagnostic."""
    files = {
        name: hashlib.sha256((source_root / name).read_bytes()).hexdigest()
        for name in SOURCE_FILES
    }
    canonical = json.dumps(files, sort_keys=True, separators=(",", ":"))
    return {
        "commit": f"diagnostic-source:{source_root.name}",
        "source_sha256": hashlib.sha256(canonical.encode()).hexdigest(),
        "files": files,
    }


def run(
    binary: Path,
    chromium: Path,
    source_root: Path,
    output: Path,
    *,
    warmup: int = 300,
    seconds: int = 600,
) -> dict:
    """Collect 300 warmup and 600 measured seconds for thread tracing only."""
    sys.path.insert(0, str(source_root))
    native_memory = importlib.import_module("benchmarks.phase2.native_memory")
    native_memory.ROOT = source_root
    original_counts = native_memory.resource_counts

    def traced_counts(parent: psutil.Process) -> dict:
        counts = original_counts(parent)
        details, complete = read_thread_details(parent.pid)
        counts["thread_details"] = details
        counts["thread_trace_complete"] = complete and len(details) == counts["threads"]
        return counts

    native_memory.resource_counts = traced_counts
    try:
        manifest_path = output.parent / f"{output.name}-source.json"
        manifest_path.write_text(
            json.dumps(build_source_manifest(source_root), indent=2),
            encoding="utf-8",
        )
        return native_memory.run(
            binary, chromium, manifest_path, output, warmup=warmup, seconds=seconds
        )
    finally:
        native_memory.resource_counts = original_counts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("chromium", type=Path)
    parser.add_argument("source_root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.binary, args.chromium, args.source_root, args.output)


if __name__ == "__main__":
    main()
