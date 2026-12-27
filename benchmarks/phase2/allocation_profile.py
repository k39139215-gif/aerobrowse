"""Retain replayable allocation observations separately from latency evidence."""

import argparse
import base64
import gc
import gzip
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
import tracemalloc
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import TypedDict


class AllocationRow(TypedDict):
    file: str
    bytes: int
    allocations: int


ROOT = Path(__file__).resolve().parents[2]
STAGES = (
    "after_engine_import",
    "after_first_fetch",
    "after_21_fetches",
    "after_close",
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_receipt(root, manifest):
    for name, expected in manifest["files"].items():
        path = root / name
        if not path.is_file() or sha256(path) != expected:
            raise RuntimeError(f"Frozen input changed: {name}")
    canonical = json.dumps(manifest["files"], sort_keys=True, separators=(",", ":"))
    return {
        "checked_at": datetime.now(UTC).isoformat(),
        "verified_files": len(manifest["files"]),
        "manifest_files_sha256": hashlib.sha256(canonical.encode()).hexdigest(),
        "source_sha256": manifest.get("source_sha256"),
        "commit": manifest.get("commit"),
    }


@lru_cache(maxsize=1)
def independent_encoding():
    import tiktoken

    folder = ROOT / "aerobrowse/token_data"
    details = json.loads((folder / "manifest.json").read_text())["cl100k_base"]
    compressed = (folder / "cl100k_base.tiktoken.gz").read_bytes()
    if hashlib.sha256(compressed).hexdigest() != details["sha256"]:
        raise ValueError("Vocabulary checksum mismatch")
    raw = gzip.decompress(compressed)
    if hashlib.sha256(raw).hexdigest() != details["raw_sha256"]:
        raise ValueError("Raw vocabulary checksum mismatch")
    ranks = {
        base64.b64decode(token, validate=True): int(rank)
        for line in raw.splitlines()
        if line
        for token, rank in [line.split()]
    }
    if len(ranks) != details["tokens"]:
        raise ValueError("Incomplete vocabulary")
    return tiktoken.Encoding(
        name="cl100k_base",
        pat_str=details["pat_str"],
        mergeable_ranks=ranks,
        special_tokens=details["special_tokens"],
    )


def replay_page(case, page, base):
    from benchmarks.compatibility.metrics import score

    scored = score(case, page, base)
    if (
        not scored["success"]
        or scored["missing_strings"]
        or scored["leaked_strings"]
        or scored["missing_actions"]
        or scored["extra_actions"]
        or any(not c["matched"] for c in scored["table_cells"])
        or any(not c["matched"] for c in scored["action_states"])
    ):
        raise ValueError(f"Page scorer rejected output: {scored}")
    encoded = independent_encoding()
    canonical = json.dumps(
        {k: v for k, v in page.items() if k != "serialized_output"},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    markdown_tokens = len(encoded.encode(page["markdown"], disallowed_special=()))
    json_tokens = len(encoded.encode(canonical, disallowed_special=()))
    json_bytes = len(canonical.encode())
    if (
        page.get("extracted_tokens") != markdown_tokens
        or page.get("serialized_output", {}).get("tokens") != json_tokens
        or page.get("serialized_output", {}).get("bytes") != json_bytes
        or page.get("tokenizer", {}).get("name") != "cl100k_base"
    ):
        raise ValueError("Exact token or serialized-byte mismatch")
    return {
        "scorer_passed": True,
        "tokens_passed": True,
        "score": scored,
        "markdown_tokens": markdown_tokens,
        "json_tokens": json_tokens,
        "json_bytes": json_bytes,
    }


def page_rows(path, count):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if [row.get("request") for row in rows] != list(range(1, count + 1)):
        raise ValueError("Raw page coverage is incomplete or out of order")
    return rows


def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def child(manifest_path, output, url):
    manifest = json.loads(manifest_path.read_text())
    write_json(output / "source-start.json", source_receipt(ROOT, manifest))
    observed = set()
    tracemalloc.start(15)
    import psutil

    from aerobrowse.engine import AeroBrowser
    from aerobrowse.security import NetworkPolicy

    parent = psutil.Process()

    def capture(stage):
        gc.collect()
        current, peak = tracemalloc.get_traced_memory()
        snapshot = tracemalloc.take_snapshot()
        rows: list[AllocationRow] = [
            {
                "file": str(item.traceback[0].filename),
                "bytes": item.size,
                "allocations": item.count,
            }
            for item in snapshot.statistics("filename")
        ]
        record = {
            "stage": stage,
            "python_current_bytes": current,
            "python_peak_bytes": peak,
            "tracer_overhead_bytes": tracemalloc.get_tracemalloc_memory(),
            "snapshot_total_bytes": sum(item["bytes"] for item in rows),
            "snapshot_total_allocations": sum(item["allocations"] for item in rows),
            "filenames": rows,
        }
        with (output / "stages.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record) + "\n")
        print(json.dumps({"stage": stage, "python_current_bytes": current}), flush=True)

    try:
        capture(STAGES[0])
        with (
            (output / "pages.jsonl").open("x", encoding="utf-8") as stream,
            AeroBrowser(
                "fidelity", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
            ) as browser,
        ):
            for index in range(1, 22):
                page = browser.fetch(url)
                stream.write(
                    json.dumps({"request": index, "raw": page}, ensure_ascii=False)
                    + "\n"
                )
                stream.flush()
                for process in parent.children(recursive=True):
                    observed.add((process.pid, process.create_time()))
                if not page.get("success"):
                    raise RuntimeError(f"Fetch failed at request {index}: {page}")
                if index == 1:
                    capture(STAGES[1])
            capture(STAGES[2])
        remaining = [p.pid for p in parent.children(recursive=True)]
        if remaining:
            raise RuntimeError(f"Descendants remain after close: {remaining}")
        capture(STAGES[3])
    finally:
        tracemalloc.stop()
        write_json(output / "source-end.json", source_receipt(ROOT, manifest))
    from importlib.metadata import version

    write_json(
        output / "profile.json",
        {
            "scope": "Traced Python allocations in the direct-engine parent only",
            "fixture": "forms-ssr",
            "url": url,
            "requests": 21,
            "pid": parent.pid,
            "created_at": parent.create_time(),
            "observed_descendants": [
                {"pid": pid, "created_at": birth} for pid, birth in sorted(observed)
            ],
            "remaining_children": remaining,
            "cgroup_root": os.environ["AEROBROWSE_CGROUP_ROOT"],
            "runtime": {
                "python": sys.version,
                "platform": platform.platform(),
                "packages": {
                    name: version(name) for name in ("psutil", "tiktoken", "playwright")
                },
            },
        },
    )


def verify(output):
    import psutil

    previous = output / "verification.json"
    if previous.exists():
        for name, expected in json.loads(previous.read_text())[
            "receipt_sha256"
        ].items():
            if sha256(output / name) != expected:
                raise ValueError(f"Archived receipt changed: {name}")
    profile = json.loads((output / "profile.json").read_text())
    frozen = json.loads((output / "freeze.json").read_text())
    source = [
        json.loads((output / f"source-{label}.json").read_text())
        for label in ("start", "end")
    ]
    for key in ("verified_files", "manifest_files_sha256", "source_sha256", "commit"):
        if source[0][key] != source[1][key]:
            raise ValueError(f"Start/end source disagreement: {key}")
    if source[0]["source_sha256"] != frozen["source_sha256"]:
        raise ValueError("Unexpected source fingerprint")
    canonical = json.dumps(frozen["files"], sort_keys=True, separators=(",", ":"))
    if (
        source[0]["manifest_files_sha256"]
        != hashlib.sha256(canonical.encode()).hexdigest()
        or source[0]["verified_files"] != len(frozen["files"])
        or source[0]["commit"] != frozen["commit"]
    ):
        raise ValueError("Source receipts disagree with the freeze manifest")
    stages = [
        json.loads(line) for line in (output / "stages.jsonl").read_text().splitlines()
    ]
    if [row["stage"] for row in stages] != list(STAGES):
        raise ValueError("Allocation stage coverage is incomplete")
    for row in stages:
        if not 0 <= row["python_current_bytes"] <= row["python_peak_bytes"]:
            raise ValueError("Invalid traced byte counts")
        for total, key in (
            ("snapshot_total_bytes", "bytes"),
            ("snapshot_total_allocations", "allocations"),
        ):
            if row[total] != sum(item[key] for item in row["filenames"]):
                raise ValueError("Allocation sums do not replay")
    case = json.loads((output / "oracle.json").read_text())
    base = profile["url"].rsplit("/", 1)[0]
    replay = [
        {"request": row["request"], **replay_page(case, row["raw"], base)}
        for row in page_rows(output / "pages.jsonl", 21)
    ]
    identities = [(profile["pid"], profile["created_at"])] + [
        (p["pid"], p["created_at"]) for p in profile["observed_descendants"]
    ]
    survivors = []
    for pid, birth in identities:
        try:
            if psutil.Process(pid).create_time() == birth:
                survivors.append(pid)
        except psutil.NoSuchProcess:
            pass
    cgroup_left = Path(profile["cgroup_root"]).exists()
    if survivors or cgroup_left or profile["remaining_children"]:
        raise ValueError(f"Cleanup failed: {survivors}, cgroup={cgroup_left}")
    return {
        "success": True,
        "source_start": source[0],
        "source_end": source[1],
        "freeze_sha256": sha256(output / "freeze.json"),
        "pages_verified": len(replay),
        "allocation_stages": len(stages),
        "observed_process_identities": len(identities),
        "survivors": survivors,
        "cgroup_left": cgroup_left,
        "page_replay": replay,
        "receipt_sha256": {
            path.name: sha256(path)
            for path in sorted(output.iterdir())
            if path.is_file() and path.name != "verification.json"
        },
    }


def run(manifest_path, output):
    from benchmarks.compatibility.fixtures import cases, fixture_servers

    if output.resolve().is_relative_to(ROOT):
        raise ValueError("Output must be outside the frozen checkout")
    output.mkdir()
    os.chown(output, 1000, 1000)
    manifest = json.loads(manifest_path.read_text())
    source_receipt(ROOT, manifest)
    write_json(output / "freeze.json", manifest)
    case = next(case for case in cases() if case["id"] == "forms-ssr")
    write_json(output / "oracle.json", case)
    with fixture_servers() as base:
        command = [
            "bash",
            str(ROOT / "scripts/run-portable-linux.sh"),
            "--",
            sys.executable,
            "-m",
            "benchmarks.phase2.allocation_profile",
            "child",
            str(manifest_path),
            str(output),
            base + "/forms-ssr",
        ]
        write_json(
            output / "command.json",
            {
                "argv": command,
                "cwd": str(ROOT),
                "started_at": datetime.now(UTC).isoformat(),
            },
        )
        started = time.monotonic()
        with (
            (output / "stdout.txt").open("x") as stdout,
            (output / "stderr.txt").open("x") as stderr,
        ):
            process = subprocess.run(
                command, cwd=ROOT, stdout=stdout, stderr=stderr, check=False
            )
    write_json(
        output / "exit.json",
        {
            "returncode": process.returncode,
            "duration_seconds": time.monotonic() - started,
        },
    )
    if process.returncode:
        raise RuntimeError(
            f"Allocation child exited {process.returncode}; see {output}"
        )
    result = verify(output)
    write_json(output / "verification.json", result)
    print(
        json.dumps(
            {key: value for key, value in result.items() if key != "page_replay"}
        ),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "child"):
        command = commands.add_parser(name)
        command.add_argument("manifest", type=Path)
        command.add_argument("output", type=Path)
        if name == "child":
            command.add_argument("url")
    replay = commands.add_parser("verify")
    replay.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        run(args.manifest.resolve(), args.output.resolve())
    elif args.command == "child":
        child(args.manifest.resolve(), args.output.resolve(), args.url)
    else:
        print(json.dumps(verify(args.output.resolve())), flush=True)


if __name__ == "__main__":
    main()
