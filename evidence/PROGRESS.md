# AeroBrowse continuation · December 16, 2026

| Phase | Commit | Status | Evidence and reason |
| --- | --- | --- | --- |
| 0 · Preflight | f73100a | DONE | [Commands and inventory](preflight/RESULTS.md) verified. Eleven pending agent-view paths preserved. |
| 1 · Agent views | 659dd0f | DONE | [Regression, gate and tokenizer](agent-views/RESULTS.md) passed. 672 Python passes, 7 skips, 22 Rust passes. All 49 chunks fit. |
| 2 · Ad frames | 4c7cd5f | DONE | [Dated amendment](ad-frames/RESULTS.md) passed for both origins. The original exclusion still failed on 63/63 archived returns. |
| 3 · Baseline | e0982fc | DONE | [18 observations](cold-start/baseline/README.md) before edits. Linux 469.94 ms, /mnt/c 1,251.95 ms. |
| 3 · Cold start | b552d78 | DONE | [Gate, equivalence and timings](cold-start/RESULTS.md). Python 694 passed, 7 skipped. Ruff, format, mypy and 22 Rust tests passed. All 21 static and 18 browser outputs matched. No cold-fetch change outside spread. |
| 3b · Linux cold comparison | 5a60899 | STOPPED | [Dated amendment](head-to-head/cold-2026-12-16/RESULTS.md). All 252 cold requests completed. Post-run full suite had 695 passes, 7 skips and one startup CPU-limit failure. |
| 4 · Browser footprint | — | PENDING | Not started after the Phase 3b gate failed. |

The December 14 failed receipts remain preserved. Existing Next.js dependencies
on Linux storage resolved the two startup failures without product or deadline
changes. Phase 3 compared 78 process results containing 118 snapshots and
independently audited their tokens. The complete Phase 3 gate passed.

Phase 3b used the same pinned binary, unchanged criteria, all 21 pages and three
rounds, with one cold call per cell and no warm calls. Medians were 416.034 ms
Turbo, 1,828.055 ms Fidelity, 51.638 ms Obscura default and 552.602 ms
networkidle0. Per-page spread classifications remain in the amendment.

**Stop at the failed post-run gate.**
`tests/runtime/test_reliability_gates.py::test_cpu_exhaustion_during_startup_returns_resource_limit`
returned `NO_ACTIVE_PAGE` instead of `WORKER_RESOURCE_LIMIT` with the 0.001-second
startup CPU budget. It passed in the earlier full run. The cause and
reproducibility are unconfirmed. No retry cleared the failure and Phase 4
did not start. All original head-to-head files remain preserved.
[Earlier issues](KNOWN-ISSUES.md) remain out of scope.
