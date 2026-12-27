"""Single registered M2 acceptance run. Failure records a NO-GO and stops."""

import hashlib
import json
import logging
import os
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

from benchmarks.compatibility.fixtures import cases, fixture_servers
from benchmarks.compatibility.metrics import score
from benchmarks.provenance import source_metadata

ROOT = Path(__file__).resolve().parents[2]
LOGGER = logging.getLogger(__name__)
TARGETS = {
    "react",
    "vue",
    "angular",
    "forms-ssr",
    "forms-csr",
    "tables-ssr",
    "tables-csr",
    "lazy-ssr",
    "lazy-csr",
    "routing-ssr",
    "routing-csr",
}


def child(case, base):
    from aerobrowse.security import NetworkPolicy
    from experiments.engine_spike.runtime import ExperimentalBrowser

    url = base + ("/" if "framework" in case else "/" + case["id"])
    result = {}
    with ExperimentalBrowser(
        NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        try:
            result["page"] = browser.fetch(url)
            result["score"] = score(case, result["page"], base)
            if case.get("transition") and result["page"]["success"]:
                transition = browser.click(case["transition"]["label"])
                result["transition"] = transition
                result["transition_passed"] = (
                    transition["success"]
                    and all(
                        s in transition["markdown"]
                        for s in case["transition"]["must_appear"]
                    )
                    and transition["url"].endswith(case["transition"]["url_path"])
                )
        except Exception as exc:
            LOGGER.exception("Experimental navigation did not complete")
            result["error"] = {"type": type(exc).__name__, "message": str(exc)}
            if browser.runtime:
                result["diagnostics"] = browser.runtime.diagnostics()
        result["network"] = browser.network
    print(json.dumps(result, ensure_ascii=False), flush=True)


def worker_command(case, base):
    arguments = [
        sys.executable,
        "-m",
        "experiments.engine_spike.matrix",
        "child",
        json.dumps(case),
        base,
    ]
    if os.environ.get("AEROBROWSE_CGROUP_ROOT"):
        return arguments
    return ["bash", str(ROOT / "scripts/run-portable-linux.sh"), "--", *arguments]


def run(output):
    output.mkdir()
    sys.path.insert(0, str(ROOT / "tests/compatibility"))
    from test_frameworks import server

    sys.path.insert(0, str(ROOT / "evidence/cold-start"))
    from equivalence import audit_page, encoder

    enc = encoder()
    provenance = source_metadata()
    selected = [case for case in cases() if case["id"] in TARGETS]
    assert len(selected) == 11
    rows = []
    with ExitStack() as stack, (output / "raw.jsonl").open("x") as stream:
        common = stack.enter_context(fixture_servers())
        origins = {
            name: stack.enter_context(server(name))
            for name in ("react", "vue", "angular")
        }
        for case in selected:
            base = origins.get(case.get("framework"), common)
            result = subprocess.run(
                worker_command(case, base),
                cwd=ROOT,
                env={**os.environ, "PYTHONPATH": str(ROOT)},
                capture_output=True,
                timeout=45,
                check=False,
            )
            (output / (case["id"] + ".stderr")).write_bytes(result.stderr)
            assert result.returncode == 0, (
                case["id"],
                result.returncode,
                result.stderr.decode()[-2000:],
            )
            observed = json.loads(result.stdout)
            scored = observed.get("score")
            passed = bool(
                scored
                and scored["success"]
                and not any(
                    scored[key]
                    for key in (
                        "missing_strings",
                        "leaked_strings",
                        "missing_actions",
                        "extra_actions",
                    )
                )
                and all(c["matched"] for c in scored["table_cells"])
                and all(c["matched"] for c in scored["action_states"])
                and (not case.get("transition") or observed.get("transition_passed"))
            )
            if "page" in observed and observed["page"]["success"]:
                audit_page(observed["page"], enc)
            row = {"fixture": case["id"], "base": base, "passed": passed, **observed}
            rows.append(row)
            stream.write(json.dumps(row, ensure_ascii=False) + chr(10))
            stream.flush()
            print(case["id"], "PASS" if passed else "FAIL", flush=True)
    assert source_metadata() == provenance
    hashes = {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in [
            ROOT / "tests/compatibility/ground_truth.json",
            ROOT / "benchmarks/compatibility/fixtures.py",
            ROOT / "benchmarks/compatibility/metrics.py",
            *[
                ROOT / "tests/compatibility" / f / "dist/app.js"
                for f in ("react", "vue", "angular")
            ],
        ]
    }
    summary = {
        "verdict": "GO_TO_M3" if all(r["passed"] for r in rows) else "NO-GO",
        "cases": len(rows),
        "passed": sum(r["passed"] for r in rows),
        "failed": [r["fixture"] for r in rows if not r["passed"]],
        "source": provenance,
        "input_sha256": hashes,
        "cpu_count": os.cpu_count(),
        "load_end": os.getloadavg(),
        "m3_started": False,
        "m4_started": False,
    }
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + chr(10))
    print(json.dumps(summary, indent=2), flush=True)
    return 0 if summary["verdict"] == "GO_TO_M3" else 1


if __name__ == "__main__":
    if sys.argv[1] == "child":
        child(json.loads(sys.argv[2]), sys.argv[3])
    else:
        raise SystemExit(run(Path(sys.argv[1]).resolve()))
