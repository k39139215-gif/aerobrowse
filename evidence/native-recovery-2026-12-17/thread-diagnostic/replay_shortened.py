"""Independently replay a shortened native thread diagnosis."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

from analyze import summarize


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(source_root: Path, run_dir: Path, output: Path) -> dict:
    sys.path.insert(0, str(source_root))
    replay_path = (
        Path(__file__).resolve().parents[3]
        / "benchmarks/phase2/native_memory_replay.py"
    )
    spec = importlib.util.spec_from_file_location("native_memory_replay", replay_path)
    replay = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(replay)

    frozen = json.loads((run_dir / "freeze.json").read_text(encoding="utf-8"))
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    for relative, expected in frozen["files"].items():
        if sha256(source_root / relative) != expected:
            raise ValueError(f"frozen input changed: {relative}")
    for boundary in ("source_start", "source_end"):
        if frozen["source_sha256"] != summary[boundary]["source_sha256"]:
            raise ValueError(f"{boundary} receipt differs from frozen manifest")
    if sha256(Path(summary["binary"])) != summary["binary_sha256"]:
        raise ValueError("native binary changed")

    cleanups = read_jsonl(run_dir / "samples.jsonl")
    scheduled = read_jsonl(run_dir / "scheduled.jsonl")
    if len(cleanups) != summary["cycles"]:
        raise ValueError("cleanup count differs from run summary")
    if any(row["processes"] != 0 or row["active_sessions"] != 0 for row in cleanups):
        raise ValueError("a post-close sample retained a child or active session")
    if any(
        row.get("thread_trace_complete") is not True
        or len(row.get("thread_details", [])) != row["threads"]
        for row in cleanups
    ):
        raise ValueError("a cleanup sample has an incomplete thread identity trace")

    operations = replay._verify_operations(
        run_dir / "operations.jsonl", summary["cycles"], replay._encoding(source_root)
    )
    peaks = replay._verify_peaks(run_dir / "pss.jsonl", summary["cycles"])
    identities = replay._verify_identities(summary, run_dir / "pss.jsonl")
    if operations["snapshots_token_verified"] != summary["snapshots_token_verified"]:
        raise ValueError("exact-token replay count differs from run summary")
    if peaks["complete_peaks"] != summary["complete_pss_cycles"]:
        raise ValueError("complete PSS replay count differs from run summary")

    result = {
        "diagnostic_only": True,
        "registered_soak_passed": False,
        "reason": "900-second shortened run with Strace attached; it cannot close the 2,100-second registered gate",
        "summary_success": summary["success"],
        "elapsed_seconds": summary["elapsed_seconds"],
        "cycles": operations["cycles"],
        "snapshots_token_verified": operations["snapshots_token_verified"],
        "complete_pss_cycles": peaks["complete_peaks"],
        "process_identities": identities["observed_identities"],
        "survivors": identities["survivors"],
        "cleanup_rows": len(cleanups),
        "scheduled_samples": len(scheduled),
        "thread_analysis": summarize(cleanups, warmup=300),
        "shortened_run_violations": summary["assessment"]["violations"],
        "source_sha256": frozen["source_sha256"],
        "binary_sha256": summary["binary_sha256"],
        "raw_sha256": {
            name: sha256(run_dir / name)
            for name in (
                "freeze.json",
                "operations.jsonl",
                "pss.jsonl",
                "samples.jsonl",
                "scheduled.jsonl",
                "summary.json",
            )
        },
    }
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source_root", type=Path)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.source_root, args.run_dir, args.output), indent=2))


if __name__ == "__main__":
    main()
