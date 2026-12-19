"""Replay the current-source native matrix without historical fixture hashes."""

import argparse
import hashlib
import json
import sys
from pathlib import Path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(root: Path, output: Path, binary: Path) -> dict[str, object]:
    sys.path.insert(0, str(root))
    from benchmarks.compatibility.fixtures import HELD_OUT, cases
    from benchmarks.compatibility.native import analyze, validate_coverage
    from benchmarks.phase2.allocation_profile import source_receipt

    frozen = json.loads((output.parent / "freeze.json").read_text())
    source = source_receipt(root, frozen)
    rows = [
        json.loads(line) for line in (output / "raw.jsonl").read_text().splitlines()
    ]
    fixtures = cases() + json.loads(HELD_OUT.read_text())
    identifiers = [case["id"] for case in fixtures]
    validate_coverage(rows, identifiers)

    saved = json.loads((output / "summary.json").read_text())
    replay = analyze(rows)
    for key, value in replay.items():
        if saved.get(key) != value:
            raise ValueError(f"Saved native summary differs from replay: {key}")
    for boundary in ("source_start", "source_end"):
        receipt = saved[boundary]
        for key in (
            "verified_files",
            "manifest_files_sha256",
            "source_sha256",
            "commit",
        ):
            if receipt[key] != source[key]:
                raise ValueError(f"Frozen source receipt differs at {boundary}: {key}")
    if (
        saved["source_start"]["manifest_files_sha256"]
        != saved["source_end"]["manifest_files_sha256"]
    ):
        raise ValueError("Source changed during native matrix")
    if sha256(binary) != saved["binary_sha256"]:
        raise ValueError("Native binary changed after the matrix")

    built_inputs = saved["built_inputs"]
    for name, expected in built_inputs.items():
        if sha256(Path(name)) != expected:
            raise ValueError(f"Built fixture changed after the matrix: {name}")

    import psutil

    identities: set[tuple[int, float]] = set()
    for row in rows:
        cleanup = row["cleanup"]
        records = cleanup["identity_records"]
        if len(records) != cleanup["observed_identities"]:
            raise ValueError(
                f"Incomplete cleanup identities: {row['round']} {row['id']}"
            )
        identities.update((entry["pid"], entry["created_at"]) for entry in records)
        if cleanup["exit"] != 0 or cleanup["survivors"] or cleanup["cgroup_left"]:
            raise ValueError(f"Cleanup failure: {row['round']} {row['id']}")
    survivors = []
    for pid, created_at in identities:
        try:
            if psutil.Process(pid).create_time() == created_at:
                survivors.append(pid)
        except psutil.NoSuchProcess:
            pass
    if survivors:
        raise ValueError(f"Observed native identities still live: {survivors}")

    expected_historical_ad = [
        {"id": "article-ad", "round": round_number, "check": boundary}
        for round_number in range(1, 4)
        for boundary in ("first_response", "ready_snapshot")
    ]
    if replay["historical_article_ad_failures"] != expected_historical_ad:
        raise ValueError("Historical article-ad results changed")
    if replay["failures"] or replay["token_checks"] != 177:
        raise ValueError("Native matrix acceptance checks failed")

    receipt_hashes = {
        path.relative_to(output).as_posix(): sha256(path)
        for path in sorted(output.rglob("*"))
        if path.is_file()
    }
    return {
        "success": True,
        "cells": len(rows),
        "fixtures": len(fixtures),
        "rounds": len({row["round"] for row in rows}),
        "token_checks": replay["token_checks"],
        "failures": replay["failures"],
        "historical_article_ad_failures": replay["historical_article_ad_failures"],
        "public_operations": sum(len(row["calls"]) for row in rows),
        "cleanup_cells": sum(
            row["cleanup"]["exit"] == 0
            and not row["cleanup"]["survivors"]
            and not row["cleanup"]["cgroup_left"]
            for row in rows
        ),
        "cleanup_identities_verified": len(identities),
        "survivors": survivors,
        "binary_sha256": saved["binary_sha256"],
        "built_inputs": built_inputs,
        "source": source,
        "fixture_source_sha256": {
            name: sha256(root / "tests/compatibility" / name)
            for name in ("ground_truth.json", "held_out.json")
        },
        "receipt_sha256": receipt_hashes,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    result = verify(args.root.resolve(), args.output.resolve(), args.binary.resolve())
    with args.report.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    print(
        json.dumps(
            {key: value for key, value in result.items() if key != "receipt_sha256"},
            indent=2,
        )
    )
