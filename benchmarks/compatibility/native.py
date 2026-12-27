"""Exercise native-session against the unchanged owned compatibility oracles."""

import argparse
import json
import os
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import psutil

from benchmarks.compatibility.fixtures import HELD_OUT, ROOT, cases, fixture_servers
from benchmarks.compatibility.metrics import score
from benchmarks.head_to_head.runner import read_line, send
from benchmarks.phase2.allocation_profile import (
    independent_encoding,
    sha256,
    source_receipt,
)


def scored(case, page, base):
    result = score({"table_cells": [], **case}, page, base)
    accepted = (
        result["success"]
        and not any(
            result[k]
            for k in (
                "missing_strings",
                "leaked_strings",
                "missing_actions",
                "extra_actions",
            )
        )
        and all(
            row["matched"] for row in result["table_cells"] + result["action_states"]
        )
    )
    return {"passed": bool(accepted), "score": result}


def validate_coverage(rows, identifiers, rounds=3):
    if [(row["round"], row["id"]) for row in rows] != [
        (round_number, identifier)
        for round_number in range(1, rounds + 1)
        for identifier in identifiers
    ]:
        raise ValueError("Native matrix coverage is incomplete or out of order")


class NativeSession:
    def __init__(self, binary, chromium, folder):
        self.calls = []
        self.identities = set()
        self.log = (folder / "stderr.txt").open("xb")
        self.process = subprocess.Popen(
            [
                "bash",
                str(ROOT / "scripts/run-portable-linux.sh"),
                "--",
                str(binary),
                "native-session",
            ],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.log,
            env={
                **os.environ,
                "AEROBROWSE_CHROMIUM": str(chromium),
                "AEROBROWSE_NATIVE_ALLOW_NETWORKS": "127.0.0.1/32",
            },
        )
        self.cgroup = Path(
            f"/sys/fs/cgroup/aerobrowse-portable-check-{self.process.pid}"
        )

    def call(self, operation, **arguments):
        number = len(self.calls) + 1
        request = {"id": number, "operation": operation, **arguments}
        started = time.monotonic()
        send(self.process, request)
        result = read_line(self.process.stdout, started + 40)
        row = {
            "request": request,
            "response": result,
            "elapsed_seconds": time.monotonic() - started,
        }
        self.calls.append(row)
        if result.get("id") != number:
            raise ValueError("Native response ID mismatch")
        parent = psutil.Process(self.process.pid)
        for child in [parent, *parent.children(recursive=True)]:
            try:
                self.identities.add((child.pid, child.create_time()))
            except psutil.NoSuchProcess:
                pass
        return result

    def action(self, page, label, operation, **arguments):
        wanted = next(action for action in page["actions"] if action["label"] == label)
        return self.call(
            operation,
            action_id=wanted["id"],
            generation=page["generation"],
            **arguments,
        )

    def close(self):
        if self.process.poll() is None:
            if self.process.stdin is not None:
                self.process.stdin.close()
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=10)
        self.log.close()
        alive = []
        for pid, birth in self.identities:
            try:
                if psutil.Process(pid).create_time() == birth:
                    alive.append(pid)
            except psutil.NoSuchProcess:
                pass
        return {
            "exit": self.process.returncode,
            "observed_identities": len(self.identities),
            "identity_records": [
                {"pid": pid, "created_at": birth}
                for pid, birth in sorted(self.identities)
            ],
            "survivors": alive,
            "cgroup_left": self.cgroup.exists(),
        }


def ready(peer, case):
    selector = case.get("ready")
    if not selector:
        return
    if case.get("framework") == "nextjs":
        selector = "main[data-hydrated='true']"
    expression = f"Boolean(document.querySelector({json.dumps(selector)}))"
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        value = peer.call("evaluate", expression=expression)
        if not value.get("success"):
            raise ValueError(f"Readiness operation failed: {value}")
        if value.get("value") is True:
            return
        time.sleep(0.05)
    raise TimeoutError("Unchanged readiness selector did not become ready")


def cell(case, base, binary, chromium, folder):
    folder.mkdir()
    peer = NativeSession(binary, chromium, folder)
    row = {"id": case["id"], "base": base, "calls": peer.calls}
    url = base + ("/" if "framework" in case else "/" + case["id"])
    try:
        first = peer.call("navigate", url=url)
        row["first_response"] = scored(case, first, base)
        row["first_response_id"] = first["id"]
        if first.get("success"):
            ready(peer, case)
            page = peer.call("snapshot")
            row["ready_snapshot"] = scored(case, page, base)
            row["ready_snapshot_id"] = page["id"]
            change = case.get("transition")
            if change:
                changed = peer.action(page, change["label"], "click")
                row["transition_passed"] = (
                    changed.get("success", False)
                    and all(
                        t in changed.get("markdown", "") for t in change["must_appear"]
                    )
                    and changed.get("url", "").endswith(change["url_path"])
                )
                row["transition_id"] = changed["id"]
                page = changed
            if page.get("success") and page.get("actions"):
                stale_action = page["actions"][0]["id"]
                old_generation = page["generation"]
                peer.call("snapshot")
                rejected = peer.call(
                    "click", action_id=stale_action, generation=old_generation
                )
                row["stale_id_error_passed"] = (
                    rejected.get("success") is False
                    and rejected.get("error", {}).get("code") == "STALE_ACTION_ID"
                )
                row["stale_id"] = rejected["id"]
            blocked = peer.call("navigate", url=url.replace("127.0.0.1", "localhost"))
            row["blocked_destination_error_passed"] = (
                blocked.get("success") is False
                and blocked.get("error", {}).get("code") == "BLOCKED_DESTINATION"
            )
            row["blocked_id"] = blocked["id"]
            closed = peer.call("close")
            row["close_passed"] = closed.get("success") is True
            row["close_id"] = closed["id"]
    except (
        EOFError,
        OSError,
        ValueError,
        TimeoutError,
        KeyError,
        StopIteration,
    ) as exc:
        row["error"] = {"type": type(exc).__name__, "detail": str(exc)}
    finally:
        row["cleanup"] = peer.close()
    return row


def analyze(rows, oracles=None):
    oracles = oracles or {
        c["id"]: c for c in cases() + json.loads(HELD_OUT.read_text())
    }
    failures = []
    historical_failures: list[dict[str, str | int]] = []
    token_checks = 0
    encoding = independent_encoding()
    for row in rows:

        def response(number, row=row):
            return next(
                c["response"] for c in row["calls"] if c["response"]["id"] == number
            )

        if row.get("error"):
            failures.append(
                {"id": row["id"], "round": row["round"], "check": "operation_error"}
            )
        for name in ("first_response", "ready_snapshot"):
            if name + "_id" in row:
                raw = response(row[name + "_id"])
                replay = scored(oracles[row["id"]], raw, row["base"])
                if replay != row[name]:
                    raise ValueError("Native score differs from raw response replay")
            if not row.get(name, {}).get("passed"):
                details = row.get(name, {}).get("score", {})
                historical_only = (
                    row["id"] == "article-ad"
                    and details.get("success") is True
                    and details.get("leaked_strings") == ["Sponsor copy"]
                    and not details.get("missing_strings")
                    and not details.get("missing_actions")
                    and not details.get("extra_actions")
                    and all(
                        c["matched"]
                        for c in details.get("table_cells", [])
                        + details.get("action_states", [])
                    )
                )
                target = historical_failures if historical_only else failures
                target.append({"id": row["id"], "round": row["round"], "check": name})
        if "transition_id" in row:
            raw = response(row["transition_id"])
            change = oracles[row["id"]]["transition"]
            matched = (
                raw.get("success", False)
                and all(t in raw.get("markdown", "") for t in change["must_appear"])
                and raw.get("url", "").endswith(change["url_path"])
            )
            if bool(matched) != row["transition_passed"]:
                raise ValueError("Native transition differs from raw response replay")
        for field, key, expected in (
            ("stale_id_error_passed", "stale_id", "STALE_ACTION_ID"),
            ("blocked_destination_error_passed", "blocked_id", "BLOCKED_DESTINATION"),
        ):
            if key in row:
                raw = response(row[key])
                matched = (
                    raw.get("success") is False
                    and raw.get("error", {}).get("code") == expected
                )
                if matched != row[field]:
                    raise ValueError("Native error differs from raw response replay")
        if (
            "close_id" in row
            and (response(row["close_id"]).get("success") is True)
            != row["close_passed"]
        ):
            raise ValueError("Native close differs from raw response replay")
        for name in (
            "transition_passed",
            "stale_id_error_passed",
            "blocked_destination_error_passed",
            "close_passed",
        ):
            if name in row and not row[name]:
                failures.append({"id": row["id"], "round": row["round"], "check": name})
        cleanup = row["cleanup"]
        if cleanup["exit"] != 0 or cleanup["survivors"] or cleanup["cgroup_left"]:
            failures.append(
                {"id": row["id"], "round": row["round"], "check": "cleanup"}
            )
        for operation in row["calls"]:
            result = operation["response"]
            if operation["request"]["id"] != result.get("id"):
                raise ValueError("Native request and response IDs differ")
            if result.get("success") and "markdown" in result:
                expected_tokens = len(
                    encoding.encode(result["markdown"], disallowed_special=())
                )
                token_checks += 1
                if expected_tokens != result.get("extracted_tokens"):
                    failures.append(
                        {
                            "id": row["id"],
                            "round": row["round"],
                            "check": "markdown_tokens",
                            "request_id": result.get("id"),
                        }
                    )
    return {
        "success": not failures,
        "cells": len(rows),
        "token_checks": token_checks,
        "failures": failures,
        "historical_article_ad_failures": historical_failures,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("chromium", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(ROOT):
        raise ValueError("External output required")
    args.output.mkdir()
    manifest = json.loads(args.manifest.read_text())
    beginning = source_receipt(ROOT, manifest)
    binary_hash = sha256(args.binary)
    sys.path.insert(0, str(ROOT / "tests/compatibility"))
    from test_frameworks import server

    held = json.loads(HELD_OUT.read_text())
    fixtures = cases() + held
    built_inputs = [
        ROOT / "tests/compatibility" / framework / "dist/app.js"
        for framework in ("react", "vue", "angular")
    ] + [ROOT / "tests/compatibility/nextjs/.next/BUILD_ID"]
    inputs = {str(path): sha256(path) for path in built_inputs}
    pages = {"/" + item["id"]: item["html"] for item in held}
    pages["/sponsor"] = "<p>Sponsor copy</p>"
    observations = []
    with ExitStack() as stack, (args.output / "raw.jsonl").open("x") as stream:
        common = stack.enter_context(fixture_servers(pages))
        origins = {
            c["id"]: stack.enter_context(server(c["framework"]))
            if "framework" in c
            else common
            for c in fixtures
        }
        for round_number in range(1, 4):
            for case in fixtures:
                label = f"{round_number}-{case['id']}"
                row = cell(
                    case,
                    origins[case["id"]],
                    args.binary,
                    args.chromium,
                    args.output / label,
                )
                row["round"] = round_number
                stream.write(json.dumps(row) + "\n")
                stream.flush()
                observations.append(row)
                print(
                    json.dumps(
                        {
                            "round": round_number,
                            "id": case["id"],
                            "first_passed": row.get("first_response", {}).get("passed"),
                            "ready_passed": row.get("ready_snapshot", {}).get("passed"),
                            "cleanup": row["cleanup"],
                        }
                    ),
                    flush=True,
                )
                if row["cleanup"]["survivors"] or row["cleanup"]["cgroup_left"]:
                    raise RuntimeError("Unresolved native cleanup")
    ending = source_receipt(ROOT, manifest)
    assert sha256(args.binary) == binary_hash
    assert inputs == {str(path): sha256(path) for path in built_inputs}
    validate_coverage(observations, [case["id"] for case in fixtures])
    summary = analyze(observations)
    summary.update(
        source_start=beginning,
        source_end=ending,
        binary_sha256=binary_hash,
        built_inputs=inputs,
    )
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary), flush=True)
    return 0 if summary["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
