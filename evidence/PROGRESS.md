# AeroBrowse continuation · December 16, 2026

| Phase | Commit | Status | Evidence and reason |
| --- | --- | --- | --- |
| 0 · Preflight | f73100a | DONE | [Commands and inventory](preflight/RESULTS.md) verified. Eleven pending agent-view paths preserved. |
| 1 · Agent views | 659dd0f | DONE | [Regression, gate and tokenizer](agent-views/RESULTS.md) passed. 672 Python passes, 7 skips, 22 Rust passes. All 49 chunks fit. |
| 2 · Ad frames | 4c7cd5f | DONE | [Dated amendment](ad-frames/RESULTS.md) passed for both origins. The original exclusion still failed on 63/63 archived returns. |
| 3 · Baseline | e0982fc | DONE | [18 observations](cold-start/baseline/README.md) before edits. Linux 469.94 ms, /mnt/c 1,251.95 ms. |
| 3 · Cold start | b552d78 | DONE | [Gate, equivalence and timings](cold-start/RESULTS.md). Python 694 passed, 7 skipped. Ruff, format, mypy and 22 Rust tests passed. All 21 static and 18 browser outputs matched. No cold-fetch change outside spread. |
| 3b · Linux cold comparison | — | PENDING | Phase 3 passed. Run only cold rows on Linux against the same pinned Obscura binary. Original head-to-head preserved. |
| 4 · Browser footprint | — | PENDING | Analysis only after Phase 3b. |

The December 14 failed receipts remain preserved. Existing Next.js dependencies
on Linux storage resolved the two startup failures without product or deadline
changes. The resumption compared 78 process results containing 118 snapshots
and independently audited their tokens. Continue with Phase 3b and then the
Phase 4 analysis. [Earlier issues](KNOWN-ISSUES.md) remain out of scope.
