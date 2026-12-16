"""Score bounded arena round trips against unchanged SSR fixture truth."""

import json

from aerobrowse.pruner import SemanticPruner
from aerobrowse.tokens import measure_output
from benchmarks.compatibility.fixtures import cases, document
from benchmarks.compatibility.metrics import score
from experiments.engine_spike.arena import Arena


def run():
    base = "http://127.0.0.1:7777"
    results = []
    for case in cases():
        if case["id"] not in {"forms-ssr", "tables-ssr", "routing-ssr"}:
            continue
        source = document(case["feature"], "ssr", base)
        arena = Arena.parse(source)
        serialized = arena.serialize()
        page = SemanticPruner().prune(serialized, base)
        page["success"] = True
        page.update(measure_output(page))
        scored = score(case, page, base)
        assert not any(
            scored[k]
            for k in (
                "missing_strings",
                "leaked_strings",
                "missing_actions",
                "extra_actions",
            )
        ), scored
        assert all(c["matched"] for c in scored["table_cells"]), scored
        assert all(c["matched"] for c in scored["action_states"]), scored
        results.append(
            {
                "fixture": case["id"],
                "nodes": len(arena.nodes),
                "score": scored,
                "page": page,
            }
        )
    assert len(results) == 3
    print(json.dumps({"passed": True, "static_cases": results}, indent=2))


if __name__ == "__main__":
    run()
