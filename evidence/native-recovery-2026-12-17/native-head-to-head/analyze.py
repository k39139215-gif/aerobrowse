"""Independently replay and summarize the native repair cold comparison."""

from __future__ import annotations

import hashlib
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

import psutil

REPO = Path(__file__).resolve().parents[4]
RUN = Path(sys.argv[1])
SOURCE = Path(sys.argv[2])
sys.path.insert(0, str(SOURCE))

from benchmarks.compatibility.fixtures import HELD_OUT, cases  # noqa: E402
from benchmarks.head_to_head.scoring import compare, evaluate  # noqa: E402
from benchmarks.phase2.native_memory_replay import _encoding  # noqa: E402

ENGINES = "NDJA"
NAMES = {
    "N": "AeroBrowse native before repair",
    "D": "Obscura default",
    "J": "Obscura networkidle0",
    "A": "AeroBrowse native after repair",
}


def main() -> None:
    fixtures = cases() + json.loads(HELD_OUT.read_bytes())
    expected = [
        (round_number, case["id"], engine)
        for round_number in range(1, 4)
        for index, case in enumerate(fixtures)
        for engine in ENGINES[(round_number - 1 + index) % 4 :]
        + ENGINES[: (round_number - 1 + index) % 4]
    ]
    rows = [
        json.loads(line)
        for line in (RUN / "matrix" / "results.jsonl").read_text().splitlines()
    ]
    keys = [(row["round"], row["id"], row["engine"]) for row in rows]
    if keys != expected or len(set(keys)) != 252:
        raise ValueError("comparison cell coverage or rotation is invalid")

    frozen_inputs = json.loads((RUN / "matrix" / "source.json").read_text())
    for path, expected_hash in frozen_inputs["inputs"].items():
        actual_hash = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        if actual_hash != expected_hash:
            raise ValueError(f"input hash mismatch for {path}")
    if frozen_inputs["source"] != json.loads((RUN / "source.before.json").read_text()):
        raise ValueError("runner source differs from frozen pre-run source")
    if frozen_inputs["source"] != json.loads((RUN / "source.after.json").read_text()):
        raise ValueError("source changed during the run")
    if (RUN / "input-hashes.before.txt").read_bytes() != (
        RUN / "input-hashes.after.txt"
    ).read_bytes():
        raise ValueError("pinned binary or Chromium hash changed")

    fixture_by_id = {case["id"]: case for case in fixtures}
    encoding = _encoding(SOURCE)
    seen: set[tuple[int, float]] = set()
    score_checks = 0
    native_token_checks = 0
    for row in rows:
        if (
            row["exit"] != 0
            or row.get("transport_failure")
            or row.get("survivors")
            or row.get("wrapper_cgroup_left")
            or len(row["requests"]) != 1
            or row["warm_ms"] is not None
        ):
            raise ValueError(f"cell lifecycle or cold-only contract failed {keys}")
        memory = row["memory"]
        peak = memory["peak"]
        if (
            not memory["valid"]
            or not peak["complete"]
            or peak["errors"]
            or len(peak["members"]) != peak["processes"]
            or not peak["members"]
            or sum(item["pss_bytes"] for item in peak["members"])
            != peak["pss_bytes"]
        ):
            raise ValueError(f"PSS observation invalid for {row['id']} {row['engine']}")
        seen.update(tuple(item) for item in memory["observed"])
        seen.update(
            (member["pid"], member["created_at"]) for member in peak["members"]
        )
        request = row["requests"][0]
        replay = evaluate(fixture_by_id[row["id"]], row["base"], row["engine"], request["raw"])
        if json.dumps(replay, sort_keys=True) != json.dumps(
            request["metrics"], sort_keys=True
        ):
            def differences(left, right, path="$"):
                if isinstance(left, dict) and isinstance(right, dict):
                    for key in sorted(set(left) | set(right)):
                        if key not in left or key not in right:
                            print(path + "." + key, "missing")
                        else:
                            differences(left[key], right[key], path + "." + key)
                elif isinstance(left, list) and isinstance(right, list):
                    if len(left) != len(right):
                        print(path + ".length", len(left), len(right))
                    for index, pair in enumerate(zip(left, right)):
                        differences(pair[0], pair[1], f"{path}[{index}]")
                elif type(left) is not type(right) or left != right:
                    print(path, repr(left), type(left).__name__, repr(right), type(right).__name__)
            differences(replay, request["metrics"])
            raise ValueError(f"scorer replay mismatch for {row['id']} {row['engine']}")
        if request["ms"] <= 0:
            raise ValueError(f"scorer replay mismatch for {row['id']} {row['engine']}")
        score_checks += 1
        if row["engine"] in "NA":
            raw = request["raw"]
            if raw.get("success") is not True or not isinstance(raw.get("markdown"), str):
                if row["engine"] == "A":
                    raise ValueError(f"repaired native result failed for {row['id']} {row['engine']}")
            else:
                tokens = len(encoding.encode(raw["markdown"], disallowed_special=()))
                if tokens != raw.get("extracted_tokens"):
                    raise ValueError(f"native exact token mismatch {row['id']} {row['engine']}")
                native_token_checks += 1

    survivors = []
    for pid, birth in seen:
        try:
            if psutil.Process(pid).create_time() == birth:
                survivors.append({"pid": pid, "created_at": birth})
        except psutil.NoSuchProcess:
            pass
    if survivors:
        raise ValueError("observed process identities remain alive")

    def values(engine: str) -> list[float]:
        return [row["cold_ms"] for row in rows if row["engine"] == engine]

    engine_stats = {
        engine: {
            "name": NAMES[engine],
            "observations": len(values(engine)),
            "median_ms": statistics.median(values(engine)),
            "minimum_ms": min(values(engine)),
            "maximum_ms": max(values(engine)),
            "scoreable_observations": sum(row["requests"][0]["metrics"] is not None for row in rows if row["engine"] == engine),
            "valid_complete_pss_observations": sum(
                row["memory"]["valid"] and row["memory"]["peak"]["complete"]
                for row in rows
                if row["engine"] == engine
            ),
            "incomplete_process_sample_observations": sum(
                row["memory"]["incomplete"] for row in rows if row["engine"] == engine
            ),
        }
        for engine in ENGINES
    }
    per_fixture_latency_and_pss = {}
    for case in fixtures:
        per_fixture_latency_and_pss[case["id"]] = {}
        for engine in ENGINES:
            cell_rows = [
                row for row in rows if row["id"] == case["id"] and row["engine"] == engine
            ]
            times = [row["cold_ms"] for row in cell_rows]
            pss_mib = [row["memory"]["peak"]["pss_bytes"] / 2**20 for row in cell_rows]
            per_fixture_latency_and_pss[case["id"]][engine] = {
                "latency_median_ms": statistics.median(times),
                "latency_minimum_ms": min(times),
                "latency_maximum_ms": max(times),
                "peak_pss_median_mib": statistics.median(pss_mib),
                "peak_pss_minimum_mib": min(pss_mib),
                "peak_pss_maximum_mib": max(pss_mib),
            }
    comparisons = {}
    for left in "NA":
        for right in "DJ":
            details = {}
            for case in fixtures:
                pair = {
                    engine: [
                        next(
                            row["cold_ms"]
                            for row in rows
                            if row["id"] == case["id"]
                            and row["round"] == round_number
                            and row["engine"] == engine
                        )
                        for round_number in range(1, 4)
                    ]
                    for engine in (left, right)
                }
                valid = all(
                    next(
                        row["requests"][0]["metrics"] is not None
                        for row in rows
                        if row["id"] == case["id"]
                        and row["round"] == round_number
                        and row["engine"] == engine
                    )
                    for engine in (left, right)
                    for round_number in range(1, 4)
                )
                details[case["id"]] = compare(pair[left], pair[right]) if valid else "n/a"
            comparisons[f"{left}-vs-{right}"] = dict(Counter(details.values()))
            comparisons[f"{left}-vs-{right}"]["per_fixture"] = details
    n_a_details = {}
    for case in fixtures:
        valid = all(
            next(
                row["requests"][0]["metrics"] is not None
                for row in rows
                if row["id"] == case["id"]
                and row["round"] == round_number
                and row["engine"] == engine
            )
            for engine in "NA"
            for round_number in range(1, 4)
        )
        n_values = [
            next(row["cold_ms"] for row in rows if row["id"] == case["id"] and row["round"] == round_number and row["engine"] == "N")
            for round_number in range(1, 4)
        ]
        a_values = [
            next(row["cold_ms"] for row in rows if row["id"] == case["id"] and row["round"] == round_number and row["engine"] == "A")
            for round_number in range(1, 4)
        ]
        n_a_details[case["id"]] = compare(n_values, a_values) if valid else "n/a"
    comparisons["N-vs-A"] = {"per_fixture": n_a_details, **dict(Counter(n_a_details.values()))}

    quality = {}
    for name, group in (("original_18", fixtures[:18]), ("held_out_3", fixtures[18:])):
        quality[name] = {}
        for engine in ENGINES:
            if not all(row["requests"][0]["metrics"] is not None for row in rows if row["engine"] == engine and row["id"] in {case["id"] for case in group}):
                quality[name][engine] = None
                continue
            scores = [
                next(
                    row["requests"][0]["metrics"]
                    for row in rows
                    if row["id"] == case["id"]
                    and row["round"] == round_number
                    and row["engine"] == engine
                )
                for case in group
                for round_number in range(1, 4)
            ]
            quality[name][engine] = {
                "strings_found": sum(score["found_strings"] for score in scores),
                "strings_expected": sum(score["expected_strings"] for score in scores),
                "exclusions_passed": sum(
                    score["prohibited_strings"] - len(score["leaked_strings"])
                    for score in scores
                ),
                "exclusion_checks": sum(score["prohibited_strings"] for score in scores),
                "correct_actions": sum(score["correct_actions"] for score in scores),
                "returned_actions": sum(score["actual_actions"] for score in scores),
                "expected_actions": sum(score["expected_actions"] for score in scores),
                "matched_cells": sum(
                    cell["matched"] for score in scores for cell in score["table_cells"]
                ),
                "expected_cells": sum(len(score["table_cells"]) for score in scores),
            }

    summary = {
        "replay_verified": True,
        "cells": len(rows),
        "requests": score_checks,
        "native_exact_token_checks": native_token_checks,
        "valid_complete_pss_cells": sum(row["memory"]["valid"] for row in rows),
        "maximum_observed_processes_by_engine": {
            engine: max(row["memory"]["processes"] for row in rows if row["engine"] == engine)
            for engine in ENGINES
        },
        "observed_process_identities": len(seen),
        "surviving_process_identities": survivors,
        "input_hashes": json.loads((RUN / "matrix" / "source.json").read_text())["inputs"],
        "source": frozen_inputs["source"],
        "binary_medians_and_ranges": engine_stats,
        "per_fixture_latency_and_peak_pss": per_fixture_latency_and_pss,
        "per_fixture_spread_classifications": comparisons,
        "quality": quality,
        "scoreability": {engine: engine_stats[engine]["scoreable_observations"] for engine in ENGINES},
        "scoreability": {engine: engine_stats[engine]["scoreable_observations"] for engine in ENGINES},
        "raw_sha256": hashlib.sha256((RUN / "matrix" / "results.jsonl").read_bytes()).hexdigest(),
    }
    (RUN / "analysis.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
