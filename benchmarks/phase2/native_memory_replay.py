"""Independently replay a registered native memory and lifecycle run."""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import math
import statistics
from pathlib import Path

import psutil

WARMUP_SECONDS = 300
MEASURED_SECONDS = 1800
SCHEDULE_INTERVAL_SECONDS = 10
HIDDEN_MARKERS = ("SHADOW_PRIVATE", "FRAME_PRIVATE")
REQUIRED_NESTED_TEXT = ("Inside shadow tree", "Inside child document")
REQUIRED_NESTED_ACTIONS = {"Frame control", "Shadow control"}


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assess_observation(cleanups: list[dict], scheduled: list[dict]) -> dict:
    """Recompute the registered gates from retained raw cleanup and schedule rows."""
    end = WARMUP_SECONDS + MEASURED_SECONDS
    measured = [
        row for row in cleanups if WARMUP_SECONDS <= row["elapsed_seconds"] < end
    ]
    bins: dict[int, list[int]] = {}
    for row in measured:
        minute = int((row["elapsed_seconds"] - WARMUP_SECONDS) // 60)
        bins.setdefault(minute, []).append(row["parent_rss_bytes"])

    violations = []
    if set(bins) != set(range(30)):
        violations.append("missing_minutes")
    if len(scheduled) != end // SCHEDULE_INTERVAL_SECONDS + 1 or [
        row.get("scheduled_seconds") for row in scheduled
    ] != list(range(0, end + 1, SCHEDULE_INTERVAL_SECONDS)):
        violations.append("scheduled_samples")
    if (
        any(not 0 <= row.get("lateness_seconds", math.inf) <= 30 for row in scheduled)
        and "scheduled_samples" not in violations
    ):
        violations.append("scheduled_samples")
    if not measured or not bins or 0 not in bins:
        return {"violations": violations + ["missing_baseline"], "success": False}

    baseline = statistics.median(bins[0])
    minima = [min(bins[minute]) for minute in range(30) if minute in bins]
    if len(minima) != 30:
        return {"violations": violations, "success": False}
    late = minima[-15:]
    slopes = [
        (late[j] - late[i]) / (j - i)
        for i in range(len(late))
        for j in range(i + 1, len(late))
    ]
    slope = statistics.median(slopes) if slopes else 0.0
    concordance = (
        sum((value > 0) - (value < 0) for value in slopes) / len(slopes)
        if slopes
        else 0.0
    )
    growth = (max(minima) - baseline) / baseline * 100
    if max(minima) - baseline > baseline * 0.02:
        violations.append("rss_magnitude")
    if concordance >= 0.6 and slope * 30 > baseline * 0.01:
        violations.append("rss_trend")

    for metric in ("threads", "fds"):
        expected = measured[0][metric]
        if any(row[metric] != expected for row in measured):
            violations.append(metric)
    for row in cleanups:
        if row["processes"] != 0 and "processes" not in violations:
            violations.append("processes")
        if row["active_sessions"] != 0 and "active_sessions" not in violations:
            violations.append("active_sessions")

    return {
        "violations": violations,
        "warmed_rss_bytes": baseline,
        "minute_minima_bytes": minima,
        "max_growth_percent": growth,
        "last_growth_bytes": minima[-1] - baseline,
        "last_growth_percent": (minima[-1] - baseline) / baseline * 100,
        "slope_bytes_per_minute": slope,
        "concordance": concordance,
        "projected_30_minute_growth_percent": slope * 30 / baseline * 100,
        "cleanup_counts": {
            metric: sorted({row[metric] for row in measured})
            for metric in ("threads", "fds", "processes", "active_sessions")
        },
        "cleanup_samples": len(measured),
        "historical_monotonic_windows": [
            index
            for index in range(len(minima) - 5)
            if all(
                right >= left
                for left, right in zip(
                    minima[index : index + 5], minima[index + 1 : index + 6]
                )
            )
            and sum(
                right > left
                for left, right in zip(
                    minima[index : index + 5], minima[index + 1 : index + 6]
                )
            )
            >= 3
        ],
        "success": not violations,
    }


def _encoding(source_root: Path):
    import tiktoken

    folder = source_root / "aerobrowse/token_data"
    details = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))[
        "cl100k_base"
    ]
    compressed = (folder / "cl100k_base.tiktoken.gz").read_bytes()
    if hashlib.sha256(compressed).hexdigest() != details["sha256"]:
        raise ValueError("compressed tokenizer vocabulary checksum mismatch")
    raw = gzip.decompress(compressed)
    if hashlib.sha256(raw).hexdigest() != details["raw_sha256"]:
        raise ValueError("raw tokenizer vocabulary checksum mismatch")
    ranks = {
        base64.b64decode(token, validate=True): int(rank)
        for line in raw.splitlines()
        if line
        for token, rank in [line.split()]
    }
    if len(ranks) != details["tokens"]:
        raise ValueError("incomplete tokenizer vocabulary")
    return tiktoken.Encoding(
        name="cl100k_base",
        pat_str=details["pat_str"],
        mergeable_ranks=ranks,
        special_tokens=details["special_tokens"],
    )


def _verify_operations(path: Path, cycles: int, encoding) -> dict:
    rows = _read_jsonl(path)
    by_iteration = {row["iteration"]: row for row in rows}
    if len(by_iteration) != len(rows) or sorted(by_iteration) != list(
        range(cycles + 1)
    ):
        raise ValueError("operation iterations are incomplete or duplicated")
    snapshots = 0
    checked_cycles = 0
    for iteration in range(cycles + 1):
        calls = by_iteration[iteration]["calls"]
        operations = [call["request"].get("operation") for call in calls]
        required = ["navigate"] if iteration == 0 else ["navigate", "fill", "click"]
        cursor = 0
        for operation in operations:
            if cursor < len(required) and operation == required[cursor]:
                cursor += 1
        if cursor != len(required) or operations.count("close") != 1:
            raise ValueError(
                f"lifecycle operation sequence failed at cycle {iteration}"
            )
        if operations[-1] != "close":
            raise ValueError(f"browser close was not last at cycle {iteration}")
        cycle_has_nested_content = False
        cycle_has_update = iteration == 0
        for call in calls:
            response = call["response"]
            if response.get("success") is not True:
                raise ValueError(f"operation failed at cycle {iteration}")
            if response.get("label") == "Updated" or any(
                action.get("label") == "Updated"
                for action in response.get("actions", [])
            ):
                cycle_has_update = True
            if "markdown" not in response:
                continue
            snapshots += 1
            markdown = response["markdown"]
            if response.get("extracted_tokens") != len(
                encoding.encode(markdown, disallowed_special=())
            ):
                raise ValueError(f"exact token mismatch at cycle {iteration}")
            serialized = json.dumps(response, ensure_ascii=False)
            if any(marker in serialized for marker in HIDDEN_MARKERS):
                raise ValueError(f"hidden marker leaked at cycle {iteration}")
            labels = {
                action.get("label")
                for action in response.get("actions", [])
                if action.get("executable")
            }
            if (
                all(text in markdown for text in REQUIRED_NESTED_TEXT)
                and REQUIRED_NESTED_ACTIONS <= labels
            ):
                cycle_has_nested_content = True
        if iteration and (not cycle_has_nested_content or not cycle_has_update):
            raise ValueError(
                f"composed content/action check failed at cycle {iteration}"
            )
        checked_cycles += int(iteration > 0)
    return {"cycles": checked_cycles, "snapshots_token_verified": snapshots}


def _verify_peaks(path: Path, cycles: int) -> dict:
    rows = _read_jsonl(path)
    if len(rows) != cycles:
        raise ValueError("PSS peak coverage does not match lifecycle cycles")
    identities = set()
    for iteration, row in enumerate(rows, 1):
        peak = row["peak"]
        members = peak["members"]
        if row["iteration"] != iteration or row["valid"] is not True:
            raise ValueError(f"PSS cycle {iteration} is incomplete")
        if (
            peak["complete"] is not True
            or peak["errors"]
            or len(members) != peak["processes"]
            or not members
            or len({member["pid"] for member in members}) != len(members)
        ):
            raise ValueError(f"PSS peak {iteration} is invalid")
        for metric in ("rss_bytes", "pss_bytes"):
            if sum(member[metric] for member in members) != peak[metric]:
                raise ValueError(f"PSS sum mismatch at cycle {iteration}")
        identities.update((member["pid"], member["created_at"]) for member in members)
        identities.update(tuple(item) for item in row["observed"])
    return {"complete_peaks": len(rows), "process_identities": len(identities)}


def _verify_identities(summary: dict, peaks_path: Path) -> dict:
    identities = {
        (int(row["pid"]), float(row["created_at"]))
        for row in summary["observed_identities"]
    }
    for row in _read_jsonl(peaks_path):
        identities.update(tuple(item) for item in row["observed"])
        identities.update(
            (member["pid"], member["created_at"]) for member in row["peak"]["members"]
        )
    survivors = []
    for pid, birth in identities:
        try:
            if psutil.Process(pid).create_time() == birth:
                survivors.append({"pid": pid, "created_at": birth})
        except psutil.NoSuchProcess:
            pass
    if survivors or summary["survivors"]:
        raise ValueError("observed process identities remain alive")
    return {"observed_identities": len(identities), "survivors": survivors}


def verify(source_root: Path, run: Path, report_path: Path) -> dict:
    frozen = json.loads((run / "freeze.json").read_text(encoding="utf-8"))
    summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    files_hash = hashlib.sha256(
        json.dumps(frozen["files"], sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    for relative, digest in frozen["files"].items():
        if _sha256(source_root / relative) != digest:
            raise ValueError(f"frozen source mismatch: {relative}")
    if frozen["source_sha256"] != summary["source_start"]["source_sha256"]:
        raise ValueError("summary start source digest mismatch")
    for boundary in ("source_start", "source_end"):
        receipt = summary[boundary]
        if (
            receipt["verified_files"] != len(frozen["files"])
            or receipt["manifest_files_sha256"] != files_hash
            or receipt["source_sha256"] != frozen["source_sha256"]
            or receipt["commit"] != frozen["commit"]
        ):
            raise ValueError(f"{boundary} receipt mismatch")
    binary = Path(summary["binary"])
    if _sha256(binary) != summary["binary_sha256"]:
        raise ValueError("native binary hash mismatch")

    cleanups = _read_jsonl(run / "samples.jsonl")
    scheduled = _read_jsonl(run / "scheduled.jsonl")
    assessment = assess_observation(cleanups, scheduled)
    if assessment != summary["assessment"]:
        raise ValueError("independent resource assessment differs from runner summary")
    if (
        summary["warmup_seconds"] != WARMUP_SECONDS
        or summary["measurement_seconds"] != MEASURED_SECONDS
    ):
        raise ValueError("registered duration mismatch")
    if summary["error"] is not None:
        raise ValueError("native memory runner recorded an execution error")
    if len(cleanups) != summary["cycles"]:
        raise ValueError("cleanup rows do not match lifecycle cycles")
    for iteration, row in enumerate(cleanups, 1):
        if (
            row["iteration"] != iteration
            or row["processes"] != 0
            or row["active_sessions"] != 0
        ):
            raise ValueError(f"cleanup failed at cycle {iteration}")
    if (
        summary["cleanup"]["exit"] != 0
        or summary["cleanup"]["survivors"]
        or summary["cleanup"]["cgroup_left"]
        or summary["survivors"]
    ):
        raise ValueError("native launcher cleanup receipt failed")

    encoding = _encoding(source_root)
    operations = _verify_operations(
        run / "operations.jsonl", summary["cycles"], encoding
    )
    if operations["snapshots_token_verified"] != summary["snapshots_token_verified"]:
        raise ValueError("token replay count differs from runner summary")
    peaks = _verify_peaks(run / "pss.jsonl", summary["cycles"])
    if peaks["complete_peaks"] != summary["complete_pss_cycles"]:
        raise ValueError("complete PSS count differs from runner summary")
    identity_check = _verify_identities(summary, run / "pss.jsonl")

    report = {
        "replay_verified": True,
        "registered_gate_passed": assessment["success"] and summary["success"],
        "violations": assessment["violations"],
        "commit": frozen["commit"],
        "source_sha256": frozen["source_sha256"],
        "frozen_files_verified": len(frozen["files"]),
        "binary_sha256": summary["binary_sha256"],
        "cycles": operations["cycles"],
        "snapshots_token_verified": operations["snapshots_token_verified"],
        "scheduled_samples": len(scheduled),
        "max_scheduled_lateness_seconds": max(
            row["lateness_seconds"] for row in scheduled
        ),
        "complete_pss_cycles": peaks["complete_peaks"],
        "process_identities": peaks["process_identities"],
        **identity_check,
        "assessment": assessment,
        "runtime_started_at": summary["source_start"]["checked_at"],
        "runtime_finished_at": summary["source_end"]["checked_at"],
        "raw_file_sha256": {
            name: _sha256(run / name)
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
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source_root", type=Path)
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(verify(args.source_root, args.run_directory, args.report), indent=2)
    )


if __name__ == "__main__":
    main()
