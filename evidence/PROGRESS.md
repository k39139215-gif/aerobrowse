# AeroBrowse continuation · December 14, 2026

| Phase | Commit | Status | Evidence and reason |
| --- | --- | --- | --- |
| 0 · Preflight | f73100a | DONE | [Commands and inventory](preflight/RESULTS.md) verified. Eleven pending agent-view paths preserved. |
| 1 · Agent views | 659dd0f | DONE | [Regression, gate and tokenizer](agent-views/RESULTS.md) passed. 672 Python passes, 7 skips, 22 Rust passes. All 49 chunks fit. |
| 2 · Ad frames | 4c7cd5f | DONE | [Dated amendment](ad-frames/RESULTS.md) passed for both origins. The original exclusion still failed on 63/63 archived returns. |
| 3 · Baseline | e0982fc | DONE | [18 observations](cold-start/baseline/README.md) before edits. Linux 469.94 ms, /mnt/c 1,251.95 ms. |
| 3 · Cold start | 00e9953 | STOPPED | [Gate and timings](cold-start/RESULTS.md). Python 685 passed, 7 skipped, 2 Next.js fixture startup timeouts. Ruff, format, mypy and 22 Rust tests passed. No cold-fetch change outside spread. |
| 3b · Linux cold comparison | — | PENDING | Blocked by Phase 3. Original head-to-head preserved. |
| 4 · Browser footprint | — | PENDING | Analysis only after Phase 3b. |

Resume Phase 3 at the Next.js server startup failure in tests/compatibility/test_frameworks.py line 78. The checkout and builds were on Linux with fixture node_modules linked to /mnt/c. The root cause is unconfirmed. Keep the gate and oracles unchanged. Rerun the full gate and verify equivalence for 18 fixtures and 21 static cases before proceeding. [Earlier issues](KNOWN-ISSUES.md) remain out of scope.
