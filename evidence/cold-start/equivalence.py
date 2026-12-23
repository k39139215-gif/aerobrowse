"""Pair unchanged fixtures on two source exports and audit every raw token count."""

import argparse
import base64
import gzip
import hashlib
import json
import os
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

import tiktoken

from benchmarks.compatibility.fixtures import HELD_OUT, ROOT, cases, fixture_servers
from benchmarks.compatibility.metrics import score
from benchmarks.provenance import source_metadata

WORK = r"""
import json,sys,psutil
from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy
case, url, mode = json.loads(sys.argv[1]), sys.argv[2], sys.argv[3]
with AeroBrowser(mode, policy=NetworkPolicy(allow_networks=('127.0.0.1/32',))) as browser:
    initial = browser.fetch(url)
    assert initial['success'], initial
    result = {'initial': initial}
    if mode == 'fidelity':
        page = browser._fidelity.current_page
        page.wait_for_selector(case['ready'], state='attached', timeout=10000)
        if case.get('framework') == 'nextjs':
            page.wait_for_selector("main[data-hydrated='true']", state='attached', timeout=10000)
        result['ready'] = browser.snapshot()
        if change := case.get('transition'):
            snapshot = result['ready']
            target = next(a for a in snapshot['actions'] if a['label']==change['label'])
            result['transition'] = browser.click(target['id'],snapshot['generation'])
result['children'] = len(psutil.Process().children(recursive=True))
print(json.dumps(result,ensure_ascii=False),flush=True)
"""


def encoder():
    root = ROOT / "aerobrowse/token_data"
    spec = json.loads((root / "manifest.json").read_bytes())["cl100k_base"]
    data = (root / "cl100k_base.tiktoken.gz").read_bytes()
    assert hashlib.sha256(data).hexdigest() == spec["sha256"]
    raw = gzip.decompress(data)
    assert hashlib.sha256(raw).hexdigest() == spec["raw_sha256"]
    ranks = {
        base64.b64decode(t): int(r)
        for t, r in (line.split() for line in raw.splitlines())
    }
    return tiktoken.Encoding(
        name="independent-cl100k",
        pat_str=spec["pat_str"],
        mergeable_ranks=ranks,
        special_tokens=spec["special_tokens"],
    )


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def count(enc, value):
    data = canonical({k: v for k, v in value.items() if k != "serialized_output"})
    return len(enc.encode(data, disallowed_special=())), len(data.encode())


def audit_page(page, enc):
    assert page["success"], page
    tokens, size = count(enc, page)
    measured = page["serialized_output"]
    assert (tokens, size) == (measured["tokens"], measured["bytes"])
    original = page["original_tokens"]
    assert measured["reduction_pct"] == (
        round((1 - tokens / original) * 100, 2) if original else 0.0
    )
    extracted = len(enc.encode(page["markdown"], disallowed_special=()))
    assert extracted == page["extracted_tokens"]
    reduction = round((1 - extracted / original) * 100, 2) if original else 0.0
    assert page["reduction_pct"] == page["token_reduction_pct"] == reduction


def normalized(page, enc):
    # Retain all content, order, statuses, hints and original/extracted metrics.
    data = json.loads(json.dumps(page))
    data.pop("elapsed_ms", None)
    for key in ("session_id", "request_id", "tab_id", "generation"):
        if data.get(key):
            data[key] = "0" * 32
    for action in data.get("actions", []):
        if action.get("generation"):
            action["generation"] = "0" * 32
            action["id"] = "0" * 32 + ":" + action["id"].rsplit(":", 1)[1]
    tokens, size = count(enc, data)
    if "serialized_output" in data:
        data["serialized_output"].update(
            tokens=tokens,
            bytes=size,
            reduction_pct=round((1 - tokens / data["original_tokens"]) * 100, 2)
            if data.get("original_tokens")
            else 0,
        )
    return data


def run(before, after, out, *, collect_differences=False):
    out.mkdir(exist_ok=False)
    enc = encoder()
    sys.path.insert(0, str(ROOT / "tests/compatibility"))
    from test_frameworks import server

    held = json.loads(HELD_OUT.read_bytes())
    pages = {"/" + c["id"]: c["html"] for c in held}
    pages["/sponsor"] = "<p>Sponsor copy</p>"
    provenance = {
        "sources": {"before": source_metadata(before), "after": source_metadata(after)},
        "before": str(before),
        "after": str(after),
        "python": sys.version,
    }
    configured = os.environ.get("AEROBROWSE_RUST_TURBO_BINARY")
    if configured:
        binary = Path(configured).resolve(strict=True)
        with binary.open("rb") as stream:
            provenance["configured_rust_turbo_binary"] = {
                "path": str(binary),
                "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
            }
    (out / "source.json").write_text(json.dumps(provenance, indent=2))
    comparisons = []
    audit_failures = []
    with ExitStack() as stack, (out / "raw.jsonl").open("x") as stream:
        common = stack.enter_context(fixture_servers(pages))
        origins = {
            c["id"]: stack.enter_context(server(c["framework"]))
            if "framework" in c
            else common
            for c in cases() + held
        }
        for i, case in enumerate(cases() + held):
            for mode in ("turbo", "fidelity") if "rendering" in case else ("turbo",):
                pair = [("before", before), ("after", after)]
                if i % 2:
                    pair.reverse()
                results = {}
                url = origins[case["id"]] + (
                    "/" if "framework" in case else "/" + case["id"]
                )
                for arm, root in pair:
                    cmd = [
                        "bash",
                        str(root / "scripts/run-portable-linux.sh"),
                        "--",
                        sys.executable,
                        "-c",
                        WORK,
                        json.dumps(case),
                        url,
                        mode,
                    ]
                    proc = subprocess.run(
                        cmd,
                        cwd=root,
                        env={**os.environ, "PYTHONPATH": str(root)},
                        text=True,
                        capture_output=True,
                        timeout=90,
                        check=False,
                    )
                    (out / f"{case['id']}-{mode}-{arm}.stderr").write_text(proc.stderr)
                    assert proc.returncode == 0, (
                        case["id"],
                        arm,
                        proc.returncode,
                        proc.stderr[-2000:],
                    )
                    raw = json.loads(proc.stdout)
                    assert raw["children"] == 0
                    results[arm] = raw
                    stream.write(
                        json.dumps(
                            {"id": case["id"], "mode": mode, "arm": arm, "result": raw},
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    stream.flush()
                    for key, page in raw.items():
                        if key == "children":
                            continue
                        try:
                            audit_page(page, enc)
                        except AssertionError as exc:
                            audit_failures.append(
                                {
                                    "id": case["id"],
                                    "mode": mode,
                                    "arm": arm,
                                    "stage": key,
                                    "reason": str(exc),
                                }
                            )
                            if not collect_differences:
                                raise
                left = {
                    k: normalized(v, enc)
                    for k, v in results["before"].items()
                    if k != "children"
                }
                right = {
                    k: normalized(v, enc)
                    for k, v in results["after"].items()
                    if k != "children"
                }
                equal = left == right
                summary = {
                    "id": case["id"],
                    "mode": mode,
                    "equal": equal,
                    "stages": list(left),
                    "sha256": hashlib.sha256(canonical(right).encode()).hexdigest(),
                }
                if mode == "fidelity":
                    metrics = score(
                        case, results["after"]["ready"], origins[case["id"]]
                    )
                    summary["metrics"] = metrics
                    assert (
                        not metrics["missing_strings"]
                        and not metrics["leaked_strings"]
                        and not metrics["missing_actions"]
                        and not metrics["extra_actions"]
                    )
                    assert all(v["matched"] for v in metrics["table_cells"])
                    assert all(v["matched"] for v in metrics["action_states"])
                    if change := case.get("transition"):
                        for arm in results:
                            transition = results[arm]["transition"]
                            assert all(
                                text in transition["markdown"]
                                for text in change["must_appear"]
                            )
                            assert transition["url"].endswith(change["url_path"])
                comparisons.append(summary)
                (out / "comparisons.json").write_text(json.dumps(comparisons, indent=2))
                print(case["id"], mode, "equal", equal, flush=True)
                if not equal:
                    (out / f"difference-{case['id']}-{mode}.json").write_text(
                        json.dumps(
                            {"before": left, "after": right},
                            indent=2,
                            ensure_ascii=False,
                        )
                    )
                    if not collect_differences:
                        raise AssertionError("Output difference")
    assert len(comparisons) == 39
    assert sum(r["mode"] == "turbo" for r in comparisons) == 21
    assert sum(r["mode"] == "fidelity" for r in comparisons) == 18
    (out / "summary.json").write_text(
        json.dumps(
            {
                "passed": all(r["equal"] for r in comparisons) and not audit_failures,
                "static": sum(r["mode"] == "turbo" for r in comparisons),
                "browser": sum(r["mode"] == "fidelity" for r in comparisons),
                "raw_responses": 78,
                "audit_failures": audit_failures,
                "differences": sum(not r["equal"] for r in comparisons),
                "collection_only": collect_differences,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--collect-differences", action="store_true")
    args = parser.parse_args()
    run(
        args.before,
        args.after,
        args.output,
        collect_differences=args.collect_differences,
    )
