# AeroBrowse continuation · December 16, 2026

| Phase | Commit | Status | Evidence and reason |
| --- | --- | --- | --- |
| 0 · Preflight | f73100a | DONE | [Commands and inventory](preflight/RESULTS.md) verified. Eleven pending agent-view paths preserved. |
| 1 · Agent views | 659dd0f | DONE | [Regression, gate and tokenizer](agent-views/RESULTS.md) passed. 672 Python passes, 7 skips, 22 Rust passes. All 49 chunks fit. |
| 2 · Ad frames | 4c7cd5f | DONE | [Dated amendment](ad-frames/RESULTS.md) passed for both origins. The original exclusion still failed on 63/63 archived returns. |
| 3 · Baseline | e0982fc | DONE | [18 observations](cold-start/baseline/README.md) before edits. Linux 469.94 ms, /mnt/c 1,251.95 ms. |
| 3 · Cold start | b552d78 | DONE | [Gate, equivalence and timings](cold-start/RESULTS.md). Python 694 passed, 7 skipped. Ruff, format, mypy and 22 Rust tests passed. All 21 static and 18 browser outputs matched. No cold-fetch change outside spread. |
| 3b · Linux cold comparison | 5a60899, recovery 713b011 | DONE after recovery | [Dated amendment](head-to-head/cold-2026-12-16/RESULTS.md) preserves all 252 cold requests and the original failed gate. [Separate recovery](cpu-budget-recovery/RESULTS.md) passed 699 Python tests with 7 skips and all 22 Rust tests. |
| CPU-budget gate recovery | 713b011 | DONE | Three failing-first regressions, 13 focused passes, full gate green. Actual CPU accounting now runs at startup, dispatch and response boundaries. |
| 4 · Browser footprint | 5c0ebb4, ffed588 | DONE | [Existing-data report](browser-footprint/RESULTS.md), all 15 members of the median tree and 945 readings across 63 trees. Independent replay passed. Fourteen descendant roles per tree remain unknown because metadata was not archived. No flags or isolation changed. |
| Verification follow-up · Windows | c02f2ac | DONE | [Targeted native run](verification-followup/RESULTS.md). Six passed, zero skipped in 2.29 seconds. Existing environment warnings preserved. |
| Verification follow-up · MCP comparison | 45d318d | DONE | [Opt-in comparison](verification-followup/RESULTS.md). Twelve verified workflows, zero errors. Five measured runs and one recorded warmup per backend. |
| Verification follow-up · CPU overhead | current milestone | DONE | [Five alternating rounds](verification-followup/RESULTS.md), 310 verified navigations and server requests. No cold, warm or helper-cost change beyond spread. Separate profile recovered after harness output-permission failure. |

The December 14 failed receipts remain preserved. Existing Next.js dependencies
on Linux storage resolved the two startup failures without product or deadline
changes. Phase 3 compared 78 process results containing 118 snapshots and
independently audited their tokens. The complete Phase 3 gate passed.

Phase 3b used the same pinned binary, unchanged criteria, all 21 pages and three
rounds, with one cold call per cell and no warm calls. Medians were 416.034 ms
Turbo, 1,828.055 ms Fidelity, 51.638 ms Obscura default and 552.602 ms
networkidle0. Per-page spread classifications remain in the amendment.

**The failed post-run gate was recovered in 713b011.** The original failure
remains preserved.
`tests/runtime/test_reliability_gates.py::test_cpu_exhaustion_during_startup_returns_resource_limit`
returned `NO_ACTIVE_PAGE` instead of `WORKER_RESOURCE_LIMIT` with the 0.001-second
startup CPU budget. Synchronous checks previously relied only on the 100 ms
watchdog's recorded error. Three new tests reproduced the missing checks before
the fix. The full recovery gate passed 699 Python tests, seven skips and all
22 Rust tests, with Ruff, formatting and configured mypy checks passing.
Phase 4 completed the existing-data analysis after this recovery. The benchmark used the
direct engine, so the supervised-worker fix adds no new timing claim.
All original head-to-head files remain preserved.
[Earlier issues](KNOWN-ISSUES.md) remain out of scope.

Phase 4 reproduces the original 575.871094 MiB median peak from all 63
15-process Fidelity trees. The selected median tree contains a 77.663086 MiB
known Python root and 498.208008 MiB across 14 unknown descendants. The
per-process table retains every PID, birth identity and reading without
inventing role assignments. Candidate reductions include their security
effects for a later decision. All 27 original comparison files and 14
recovery receipts verified. Phase 5 was not started.
