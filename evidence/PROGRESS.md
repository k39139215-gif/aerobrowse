# AeroBrowse continuation · December 17, 2026

| Phase | Commit | Status | Evidence and reason |
| --- | --- | --- | --- |
| 0 · Preflight | f73100a | DONE | [Commands and inventory](preflight/RESULTS.md) verified. Eleven pending agent-view paths preserved. |
| 1 · Agent views | 659dd0f | DONE | [Regression, gate and tokenizer](agent-views/RESULTS.md) passed. 672 Python passes, 7 skips, 22 Rust passes. All 49 chunks fit. |
| 2 · Ad frames | 4c7cd5f | DONE | [Dated amendment](ad-frames/RESULTS.md) passed for both origins. The original exclusion still failed on 63/63 archived returns. |
| 3 · Baseline | e0982fc | DONE | [18 observations](cold-start/baseline/README.md) before edits. Linux 469.94 ms, /mnt/c 1,251.95 ms. |
| 3 · Cold start | b552d78 | DONE | [Gate, equivalence and timings](cold-start/RESULTS.md). Python 694 passed, 7 skipped. Ruff, format, mypy and 22 Rust tests passed. All 21 static and 18 browser outputs matched. No cold-fetch change outside spread. |
| Rust port continuation | this evidence checkpoint | STRICT PARITY FAILED | [Rust port results](rust-port/RESULTS.md). Explicit source-node counts matched in all 21 static pairs. All 18 browser comparisons and 118 raw snapshot audits passed. The full 771-test Python discovery passed with 764 passed and 7 skipped. Strict static responses still differ in tokenizer provenance and the resulting serialized metrics. M4 remains failed. |
| 3b · Linux cold comparison | 5a60899, recovery 713b011 | DONE after recovery | [Dated amendment](head-to-head/cold-2026-12-16/RESULTS.md) preserves all 252 cold requests and the original failed gate. [Separate recovery](cpu-budget-recovery/RESULTS.md) passed 699 Python tests with 7 skips and all 22 Rust tests. |
| CPU-budget gate recovery | 713b011 | DONE | Three failing-first regressions, 13 focused passes, full gate green. Actual CPU accounting now runs at startup, dispatch and response boundaries. |
| 4 · Browser footprint | 5c0ebb4, ffed588 | DONE | [Existing-data report](browser-footprint/RESULTS.md), all 15 members of the median tree and 945 readings across 63 trees. Independent replay passed. Fourteen descendant roles per tree remain unknown because metadata was not archived. No flags or isolation changed. |
| Verification follow-up · Windows | c02f2ac | DONE | [Targeted native run](verification-followup/RESULTS.md). Six passed, zero skipped in 2.29 seconds. Existing environment warnings preserved. |
| Verification follow-up · MCP comparison | 45d318d | DONE | [Opt-in comparison](verification-followup/RESULTS.md). Twelve verified workflows, zero errors. Five measured runs and one recorded warmup per backend. |
| Verification follow-up · CPU overhead | 1e0df46 | DONE | [Five alternating rounds](verification-followup/RESULTS.md), 310 verified navigations and server requests. No cold, warm or helper-cost change beyond spread. Separate profile recovered after harness output-permission failure. |
| Verification follow-up · Current process roles | 0a9ddba | DONE | [18 cells and full replay](verification-followup/RESULTS.md). 378 verified outputs, 1,664 complete samples and 288 identified peak members. Classification corrections preserve original data. |
| Verification follow-up · Python allocations | 0a9ddba | DONE with limits | [Separate four-stage observation](verification-followup/RESULTS.md). 21 success/marker checks and zero children after close. Raw pages and start/end digest were not retained. |
| Verification follow-up · Hosted CI and macOS | 0a9ddba | NOT ESTABLISHED BY INSPECTED ROUTES | [Read-only access evidence](verification-followup/platforms/access.json). Remote lacks local checkpoint, no push authorized, no macOS runtime established. |
| 5 · Registration | 974416b | DONE | [Design](engine-spike/DESIGN.md) and [criteria](engine-spike/PROTOCOL.md) committed before engine runs. |
| 5 · M1 arena DOM | feb2ec2 | DONE | [M1 results](engine-spike/m1/RESULTS.md). Two focused passes and all three static SSR payload scores passed. |
| 5 · M2 embedded engine | 1dccc5e | STOPPED / NO-GO | [M2 results](engine-spike/m2/RESULTS.md). Eight of eleven cases passed. React, Vue and Angular failed. Offline score, token, input-hash and cleanup replay passed. |
| 5 · M2 recovery | 18c792a | PASS / RECOVERED | [Dated amendment](engine-spike/m2-recovery-2026-12-20/RESULTS.md). The later matrix passed 11/11 registered cases. Independent tokenizer/scorer replay passed, 57/57 strings, 36/36 actions, 24/24 table cells, 7/7 states, zero leaks across 51 markers, and 2/2 transitions. The original failure remains unchanged. |
| 5 · M3 iframes and open shadow DOM | 723d447 | PASS | [M3 results](engine-spike/m3/RESULTS.md). Six owned SSR/CSR iframe and open-shadow cases passed, 14/14 required strings, 6/6 actions, zero hidden leaks across 42 markers. Independent replay passed all six tokenizer audits. The unchanged M2 matrix also passed 11/11. M4 cold navigation, page peak PSS, and 200-cycle lifecycle criteria remain unmeasured. |
| Rust Turbo persistent session | 94c611c | PASS / REPEATED WORKLOAD | [Results and raw rounds](rust-turbo/RESULTS.md). Rust tests 32 passed, one explicit ignore; format and strict Clippy passed. Three alternating rounds measured 110.623 ms median for fresh one-shot fetches and 18.146 ms for persistent warm fetches. This change does not route the Python SDK through Rust. |
| 5 · M4 measurement | uncommitted | REGISTERED | [M4 protocol](engine-spike/m4/PROTOCOL.md) registers 17 M2/M3 fixtures, three cold rounds, 20 warm runs per cell, PSS/process observations, SSRF checks, tokenizer/scorer replay, and a 200-cycle lifecycle gate. An earlier pilot failed its warm token-field audit and is excluded from acceptance. |
| Unfinished-work audit | 6b5f233 | DONE as an audit | [Current gap inventory](verification-gaps-2026-12-16/RESULTS.md) tracks 32 items and nine closed or superseded groups. Expanded quality checks retain failures. No product or engine work resumed. |
| Verification renewal · Allocation preparation | cd15d37 | DONE | [Failing-first checks and protocol](verification-renewal-2026-12-17/allocations/RESULTS.md). Four focused tests, Ruff, formatting and focused mypy passed. |
| Verification renewal · Allocation observation | 3b79201 | DONE for new evidence | [Retained profile and replay](verification-renewal-2026-12-17/allocations/RESULTS.md). 21 scorer/token passes, four stages, 1,468 source files verified at both boundaries, zero surviving observed identities or run cgroup. Historical omissions remain. |
| Verification renewal · Python memory preparation | b08cb39 | DONE | [Existing protocol and preflight](verification-renewal-2026-12-17/memory/RESULTS.md). All 21 memory-harness tests passed. |
| Verification renewal · Full Python memory gate | 80ddaa5 | DONE for current source | [Full run and independent replay](verification-renewal-2026-12-17/memory/RESULTS.md). 1,800.806 measured seconds, 586 cycles, all 211 samples and 586 complete PSS peaks. Maximum minute-minimum growth 4,096 bytes, flat cleanup, no observed survivors or runner cgroups. |
| Verification renewal · Native matrix preparation | 2cf0d03 | DONE for preparation | [Failing-first tests and protocol](verification-renewal-2026-12-17/native/RESULTS.md). Seven combined allocation/native tests passed, including four native tests. |
| Verification renewal · Native matrix observation | db1eb54 | STOPPED / FAILED | [Matrix and independent replay](verification-renewal-2026-12-17/native/RESULTS.md). All 63 cells completed, with 177 exact Markdown token passes. Both table cases failed at first and readiness-assisted boundaries in all three rounds. Structured table expectations matched 0 / 72 at each boundary. |
| Verification renewal · Native memory and lifecycle soak | — | NOT STARTED | The completed native compatibility gate failed. The registered stop rule applies, so native memory growth and sustained lifecycle behavior remain unmeasured. |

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
recovery receipts verified. Phase 5 had not started at the Phase 4 checkpoint.

The subsequent verification follow-up closes the six Windows checks and
opt-in MCP comparison in separate runs. CPU-overhead differences remain
within spread. Fresh direct/SDK trees and a separate allocation profile are
reported in [the follow-up](verification-followup/RESULTS.md), with
independent hash, process-sample, scorer and exact-token replay. The new
roles do not recover historical PID roles. No product or dependency changed.
Hosted validation of the local revision and macOS execution were not established by the inspected routes.

The [December 16 follow-up report](FOLLOWUP-REPORT-2026-12-16.md) consolidates
the finished measurements, validation receipts and remaining platform limits.

The subsequent authorized Phase 5 spike reached its registered M2 stop.
The exact eleven-case result is eight passes and three framework failures.
The successful forms, tables, lazy and routing pairs do not establish
framework compatibility. M3 and M4 remain unstarted. The assistant chose
a 90-minute active implementation timebox. Registration to saved M2 summary
spanned 32.1125 wall minutes, with active minutes not separately instrumented.
The original gate failure and every raw row remain preserved. Product paths,
fixtures and all earlier result files remain unchanged.
The [final phase report](FINAL-REPORT-2026-12-16.md) consolidates all phases
through the failed M2 gate. The earlier follow-up report remains a
historical checkpoint from before Phase 5 authorization.

The subsequent unfinished-work audit rechecked the source and available
access. It found six Ruff findings, twelve unformatted files and seventeen
benchmark type errors in five files within the expanded diagnostic scope.
GitHub lacks audited commit d2ff603. No usable macOS runtime was established,
and both actual-model evaluation settings are absent in Windows and WSL.
The [inventory](verification-gaps-2026-12-16/RESULTS.md) separates local
measurement work, stopped Phase 5 criteria, inspected implementation and
observations absent from the inspected archives. Other recovery sources
were not exhausted. It preserves every earlier
report and does not relabel any failed or unmeasured gate as complete.


The user's December 17 correction requires testing before asserting a limit.
The [classification amendment](verification-gaps-2026-12-17/RESULTS.md)
therefore supersedes stronger access and irrecoverability labels from the
earlier gap inventory. Unrun checks remain unknown, observed failures stay
scoped to their cases, and code refusals describe the inspected launch path.
No universal limit follows from the 32 inventory entries. The M2 stop comes
from the user's explicit master plan. The assistant-selected 90-minute
duration is not a user-imposed general ceiling. No engine or browser workload
was restarted, and all earlier raw evidence remains unchanged.

The subsequent [December 17 renewal amendment](verification-renewal-2026-12-17/RESULTS.md)
updates G09 to G12 with new observations while preserving both earlier audits.
Allocation replay and the full-duration Python memory gate passed for their
frozen sources. The native matrix then failed structured table extraction
against the unchanged scorer. Its receipts report successful cleanup in all
63 cells, but omit full PID/birth-time lists. Canonical JSON metrics are absent
from native snapshots. Work stopped at that actual failed gate. No product
repair or native soak ran, and the separate experimental M2 stop remains in force.

The user subsequently authorized [native recovery and measured improvement](native-recovery-2026-12-17/PLAN.md),
including fixing failed gates and reading Obscura's official architecture/source.
The stopped observations above remain historical. Recovery starts with native
table preservation before dependent soak and performance measurements.

| Recovery milestone | Commit | Status | Evidence |
| --- | --- | --- | --- |
| Native structured tables | ff2ab46 | DONE | [Full matrix and independent replay](native-recovery-2026-12-17/RESULTS.md). All 63 cells, 177 exact token checks, 72/72 table cells at each boundary and 1,386 independently rechecked identities. Historical article-ad failures remain explicit. |
| Expanded quality and full gate | 14ab7a8 | DONE | 717 Python passed, seven explicit skips and 25 Rust passed. Expanded Ruff/formatting and both mypy scopes passed. Original harness failures are preserved. |
| Native sustained memory | 445b34b | FAILED / THREAD STABILITY | [Registered run and independent replay](native-recovery-2026-12-17/soak-registered/RESULTS.md). The 300-second warmup and 1,800-second measurement completed with 613 cycles, 1,840 exact token checks, 613 complete PSS peaks and all 211 scheduled samples. Cleanup threads changed from 15 to 16 at cycle 250. Other registered checks passed. Cause remains unproven and dependent measurements are paused while it is diagnosed. |
| Current-source startup and native matrix | 029184c | PASS / WITHIN SPREAD | [Current results](native-current/RESULTS.md). The failed first matrix attempt is preserved. The full rerun passed 63 cells, 177 token checks, and independent cleanup replay. Startup comparisons remain within spread. |
| Native startup profiling | this evidence checkpoint | MEASURED | Three diagnostic processes measured tokenizer initialization at 104.394–110.551 ms. Two controlled paired runs also show all four loopback conditions within spread. |
| Native thread repair | 4d3639d | DONE | Dedicated joined output writer removed the late Tokio blocking stdout thread. Failing-first source regression and Rust gate passed. |
| Native sustained memory after repair | this evidence checkpoint | PASS | [Independent replay](native-recovery-2026-12-17/thread-fix/soak-registered-passing/verification.json) passed the registered 300 + 1,800 second gate. 600 cycles, 1,801 exact token checks, 600 complete PSS peaks, 211 scheduled samples, 12,622 identities, zero survivors, stable 16 threads and 9 file descriptors. The historical failed 613-cycle soak remains preserved. Runtime timestamp chronology discrepancy remains unresolved. |
| Native repaired head-to-head | this evidence checkpoint | COMPLETE / SPREAD CLASSIFIED | [Dated amendment](native-recovery-2026-12-17/native-head-to-head/RESULTS.md). 252 cold-only cells across 21 pages and three rounds. All scores replayed, 126 native token checks passed, 252 complete PSS peaks, 2,898 identities rechecked, no survivors. Repair timing was within spread on 21/21 pages. Both native binaries lost to both Obscura configurations on latency and peak PSS for 21/21 pages. Repaired native table score was 72/72, while Obscura omitted structured table data and leaked hidden fixture content. An invalid fixture run is retained separately. Runtime chronology mismatch remains documented. |
| 5 · M4 measurement | 3cd3f6e, 47bbf3f | STOPPED / FAILED | [M4 results](engine-spike/m4/RESULTS.md). The repaired SSRF gate passed and the 200-cycle lifecycle gate passed. The complete 51-cell M4 matrix had 0 compliant rows. All 213 required strings and 126 actions matched with zero hidden leaks, but every cold row exceeded 300 ms, three Angular rows exceeded 100 MiB PSS, and 34 rows had incomplete process samples. |

The current-source checkpoint passed 15 focused Python tests. The retained full
gate passed 721 Python tests with seven skips and 27 Rust tests with one ignored
profiling test. Equivalence passed 21 static and 18 browser cases across 78 raw
responses. The subsequent registered native memory run completed and failed its
thread-stability check. Independent replay verified the frozen source, binary,
all exact token counts, PSS peaks, scheduled samples and process cleanup. The
thread count changed from 15 to 16 at 839.90 seconds and remained at 16. Its raw
process sample records counts only, so the new thread's identity and cause are
not established.

WSL receipt timestamps range from December 19, 2026 13:35 UTC through 14:07 UTC.
The client date context for this continuation is December 14, 2026. This
chronology mismatch remains unresolved. The original timestamps are retained in
the evidence.

The native memory receipts carry timestamps from December 19, 2026 14:49:55 UTC
through 15:25:05 UTC. This extends the observed chronology discrepancy. Do not
interpret those timestamps as the client-local current date.
