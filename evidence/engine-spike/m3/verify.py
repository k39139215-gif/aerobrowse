"""Independent replay of the M3 fixture scores and tokenizer counts."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evidence/cold-start"))

from benchmarks.compatibility.fixtures import cases
from benchmarks.compatibility.metrics import score
from equivalence import audit_page, encoder

HERE = Path(__file__).parent
TARGETS = {
    "same-frame-ssr",
    "same-frame-csr",
    "cross-frame-ssr",
    "cross-frame-csr",
    "shadow-ssr",
    "shadow-csr",
}
rows = [
    json.loads(line)
    for line in (HERE / "raw.jsonl").read_text().splitlines()
    if line
]
fixtures = {case["id"]: case for case in cases()}
assert {row["fixture"] for row in rows} == TARGETS
tokenizer = encoder()
counts = {
    "cases": len(rows),
    "token_audits": 0,
    "required_strings": 0,
    "found_strings": 0,
    "expected_actions": 0,
    "correct_actions": 0,
    "hidden_markers": 0,
    "hidden_leaks": 0,
    "network_requests": 0,
}
problems = []
for row in rows:
    case = fixtures[row["fixture"]]
    base = row.get("base")
    if base is None:
        base = next(
            (
                request["url"].rsplit("/", 1)[0]
                for request in row["network"]
                if request["kind"] == "navigation"
            ),
            "",
        )
    replay = score(case, row["page"], base)
    if replay != row["score"]:
        problems.append({"fixture": row["fixture"], "kind": "score mismatch"})
    if not row["passed"]:
        problems.append({"fixture": row["fixture"], "kind": "matrix failed"})
    audit_page(row["page"], tokenizer)
    counts["token_audits"] += 1
    counts["required_strings"] += replay["expected_strings"]
    counts["found_strings"] += replay["found_strings"]
    counts["expected_actions"] += replay["expected_actions"]
    counts["correct_actions"] += replay["correct_actions"]
    counts["hidden_markers"] += replay["prohibited_strings"]
    counts["hidden_leaks"] += len(replay["leaked_strings"])
    counts["network_requests"] += len(row["network"])
    if row["fixture"].startswith("cross-frame") and any(
        request["kind"] == "iframe" for request in row["network"]
    ):
        problems.append({"fixture": row["fixture"], "kind": "cross-origin request"})
assert not problems, problems
result = {
    "status": "PASS",
    "counts": counts,
    "problems": problems,
    "tokenizer_audit": "independent vocabulary-backed canonical JSON and Markdown token verification",
}
(HERE / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
