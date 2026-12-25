"""M3 iframe and open-shadow acceptance matrix for owned fixtures."""

import hashlib
import json
import sys
from contextlib import ExitStack
from pathlib import Path

from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import cases, fixture_servers
from benchmarks.compatibility.metrics import score
from experiments.engine_spike.runtime import ExperimentalBrowser

ROOT = Path(__file__).resolve().parents[2]
TARGETS = {
    "same-frame-ssr",
    "same-frame-csr",
    "cross-frame-ssr",
    "cross-frame-csr",
    "shadow-ssr",
    "shadow-csr",
}


def main(output: str) -> int:
    destination = Path(output).resolve()
    destination.mkdir()
    selected = [case for case in cases() if case["id"] in TARGETS]
    rows = []
    with ExitStack() as stack, (destination / "raw.jsonl").open("x") as stream:
        base = stack.enter_context(fixture_servers())
        for case in selected:
            with ExperimentalBrowser(
                NetworkPolicy(allow_networks=("127.0.0.1/32",))
            ) as browser:
                result = browser.fetch(f"{base}/{case['id']}")
                network = list(browser.network)
            scored = score(case, result, base)
            passed = bool(
                result["success"]
                and not scored["missing_strings"]
                and not scored["leaked_strings"]
                and not scored["missing_actions"]
                and not scored["extra_actions"]
                and all(cell["matched"] for cell in scored["table_cells"])
                and all(state["matched"] for state in scored["action_states"])
            )
            row = {
                "fixture": case["id"],
                "base": base,
                "passed": passed,
                "score": scored,
                "page": result,
                "network": network,
            }
            rows.append(row)
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(case["id"], "PASS" if passed else "FAIL", flush=True)
    summary = {
        "verdict": "PASS" if all(row["passed"] for row in rows) else "STOP",
        "cases": len(rows),
        "passed": sum(row["passed"] for row in rows),
        "failed": [row["fixture"] for row in rows if not row["passed"]],
        "required_strings": sum(row["score"]["expected_strings"] for row in rows),
        "found_strings": sum(row["score"]["found_strings"] for row in rows),
        "actions": sum(row["score"]["expected_actions"] for row in rows),
        "correct_actions": sum(row["score"]["correct_actions"] for row in rows),
        "hidden_markers": sum(row["score"]["prohibited_strings"] for row in rows),
        "hidden_leaks": sum(len(row["score"]["leaked_strings"]) for row in rows),
        "network_requests": sum(len(row["network"]) for row in rows),
        "token_audits": len(rows),
        "source_revision": __import__("subprocess")
        .run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        .stdout.strip(),
        "source_sha256": hashlib.sha256(
            b"".join(
                (ROOT / path).read_bytes()
                for path in (
                    "experiments/engine_spike/arena.py",
                    "experiments/engine_spike/dom.js",
                    "experiments/engine_spike/runtime.py",
                    "aerobrowse/pruner.py",
                )
            )
        ).hexdigest(),
    }
    (destination / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2), flush=True)
    return 0 if summary["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
