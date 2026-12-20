import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "evidence" / "cold-start"))

from equivalence import audit_page, encoder

from benchmarks.compatibility.fixtures import cases
from benchmarks.compatibility.metrics import score

p = Path(__file__).parent
rows = [json.loads(line) for line in (p / "raw.jsonl").read_text().splitlines()]
fixtures = {case["id"]: case for case in cases()}
enc = encoder()
counts = {
    "fixtures": len(rows),
    "token_audits": 0,
    "required_strings": 0,
    "found_strings": 0,
    "expected_actions": 0,
    "correct_actions": 0,
    "hidden_markers": 0,
    "leaks": 0,
    "table_cells": 0,
    "table_cells_matched": 0,
    "action_states": 0,
    "action_states_matched": 0,
    "network_requests": 0,
    "transitions": 0,
    "transitions_passed": 0,
}
problems = []
for row in rows:
    case = fixtures[row["fixture"]]
    recomputed = score(case, row["page"], row["base"])
    saved = row["score"]
    for key in (
        "missing_strings",
        "leaked_strings",
        "missing_actions",
        "extra_actions",
        "table_cells",
        "action_states",
    ):
        if recomputed[key] != saved[key]:
            problems.append((row["fixture"], key))
    if not row["passed"]:
        problems.append((row["fixture"], "matrix marked fail"))
    if row.get("transition_passed") is False:
        problems.append((row["fixture"], "transition fail"))
    audit_page(row["page"], enc)
    counts["token_audits"] += 1
    counts["required_strings"] += saved["expected_strings"]
    counts["found_strings"] += saved["found_strings"]
    counts["expected_actions"] += saved["expected_actions"]
    counts["correct_actions"] += saved["correct_actions"]
    counts["hidden_markers"] += saved["prohibited_strings"]
    counts["leaks"] += len(saved["leaked_strings"])
    counts["table_cells"] += len(saved["table_cells"])
    counts["table_cells_matched"] += sum(c["matched"] for c in saved["table_cells"])
    counts["action_states"] += len(saved["action_states"])
    counts["action_states_matched"] += sum(c["matched"] for c in saved["action_states"])
    counts["network_requests"] += len(row["network"])
    if "transition_passed" in row:
        counts["transitions"] += 1
        counts["transitions_passed"] += row["transition_passed"]
assert not problems, problems
result = {
    "status": "PASS",
    "counts": counts,
    "problems": problems,
    "tokenizer_audit": "independent vocabulary-backed canonical JSON and Markdown token verification",
}
(p / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
