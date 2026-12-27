# AeroBrowse recovery and Phase 4 report · December 16, 2026

The startup CPU-budget gate is fixed and the complete Linux gate passed.
Phase 4 completed the requested footprint analysis from existing data.
The implementation and evidence are committed locally. No push or merge.

| Phase | Status | Evidence commit | Result |
| --- | --- | --- | --- |
| 0 · Preflight | DONE | f73100a | Existing pending work preserved and execution verified. |
| 1 · Agent views | DONE | 659dd0f | Regression, full gate and independent paging/token experiment passed. |
| 2 · Ad-frame oracle amendment | DONE | 4c7cd5f, report ebf35b7 | Origin-specific amendment passed while the old failure remained recorded. |
| 3 · Baseline | DONE before optimization | e0982fc | Linux cold 469.94 ms and mounted-filesystem cold 1,251.95 ms. |
| 3 · Cold-start implementation | DONE | b552d78, progress f0736dc | 694 Python passes, seven skips, 22 Rust passes. All 21 static and 18 browser equivalence cases matched. No cold-fetch change beyond measured spread. |
| 3b · Linux cold-only comparison | DONE after separate gate recovery | ab7e061, 5a60899 | All 252 cold cells saved. Original post-run gate failed and remains preserved. |
| CPU-budget recovery | DONE | 713b011, progress b53abf6 | Three failing-first regressions, 13 focused passes, 699 full Python passes, seven skips and all 22 Rust tests passed. |
| 4 · Browser footprint | DONE | 5c0ebb4, export correction ffed588 | Replayed 63 complete trees and 945 member readings. All 27 original files preserved. No flag or isolation change. |
| 5 · Engine feasibility spike | NOT STARTED | — | Outside this continuation's scope. |

## Gate recovery

The original failure expected `WORKER_RESOURCE_LIMIT` with a 0.001-second
startup CPU budget and received `NO_ACTIVE_PAGE`. CPU checks had relied on
the error recorded by the 100 ms watchdog. A fast worker could complete
startup and a request before its next sample.

The fix reads real cumulative group CPU after the READY handshake, before
dispatch and before returning a response. Exhaustion and unavailable
accounting retain explicit resource errors. The watchdog still terminates
in-flight groups. The CPU budget and watchdog interval were unchanged.

Three tests failed against the original code, then passed with the fix. They
cover startup exhaustion, accounting loss and CPU consumed while an owned
HTTP response waits. The focused 13-test run and full suite include the
original failure. The full Linux gate passed 699 Python tests with seven
skips in 1,095.67 seconds, Ruff, formatting, both configured mypy scopes,
Cargo formatting, strict Clippy and all 22 Rust tests. All 200 lifecycle
observations had two threads, 16 descriptors and zero descendants.

The [recovery report](cpu-budget-recovery/RESULTS.md) links all red, focused
and full receipts. These checks overlap and should not be added together as
unique tests. The fix adds synchronous accounting reads. Their latency cost
has not been benchmarked. The cold comparison used the direct engine, so
its 252 cells were retained without rerunning them as a runtime-gate retry.

## Cold comparison still shows a substantial gap

The [dated Linux amendment](head-to-head/cold-2026-12-16/RESULTS.md) remains
unchanged, including its historical failed gate. These measurements were
already complete before the CPU recovery. Each mode has 63 cold observations
over the same 21 pages and three rounds. No warm request was included.

| Configuration | Cold median ms | Minimum–maximum ms |
| --- | --- | --- |
| Turbo | 416.034 | 385.206–759.158 |
| Fidelity | 1,828.055 | 1,548.705–4,089.130 |
| Obscura default | 51.638 | 34.024–670.200 |
| Obscura networkidle0 | 552.602 | 536.543–1,113.630 |

| Pair | Per-page wins / losses / within spread / ties | Aggregate median ratio |
| --- | --- | --- |
| Turbo vs default | 0 / 19 / 2 / 0 | 8.06× |
| Turbo vs networkidle0 | 17 / 0 / 4 / 0 | 0.75× |
| Fidelity vs default | 0 / 20 / 1 / 0 | 35.40× |
| Fidelity vs networkidle0 | 0 / 20 / 1 / 0 | 3.31× |

Ratios describe aggregate medians. The spread rule applies separately to
each page. Returned work differs across modes. Earlier mounted-filesystem
results differ in source, storage and observation window, so cross-run
reductions cannot isolate an optimization effect. The controlled Phase 3
before/after experiment found no end-to-end cold-fetch change beyond spread.

## Browser footprint and decision candidates

The [Phase 4 report](browser-footprint/RESULTS.md) analyzes the December 13
archive, whose direct-engine trees include cold and 20 warm requests. It
does not measure the current supervised SDK. The 63 retained peaks have
15 members each, with a median PSS of 575.871094 MiB and a range of
556.272461–899.517578 MiB. All 945 member readings independently verified.

For a coherent per-process breakdown, I selected the actual median tree,
forms-ssr round 2. Its known Python parent uses 77.663086 MiB and its 14
descendants use 498.208008 MiB. Each member's PID, creation identity and exact
PSS appear in the [breakdown](browser-footprint/BREAKDOWN.md) and CSV. The
archive lacks descendant command lines and parent links, so those 14 roles
remain unknown. Size and list order were not used to assign browser roles.

The four smallest members sum to 2.641602 MiB, while the four largest sum to
388.342773 MiB. Neither sum establishes a removable saving. The report lists
parent allocation work, explicit use of Turbo for eligible static tasks,
protocol-client investigation, browser reuse and pooling, and process-policy
changes with the security effect of each. It recommends gathering role and
allocation evidence before selecting a descendant reduction. No reduction
was implemented. Browser flags and isolation were unchanged.

The independent verifier checks all exported readings, totals, per-size-rank
statistics, all 27 original comparison files and 14 recovery receipts.
The CSV writer was corrected to emit LF endings and the exports were
regenerated and verified. No product change followed the passing full gate.
No new dependency or pickle cache was added.

## Limits and remaining work

Seven Python checks remain skipped, covering five Windows cases, the opt-in
runtime comparison and a host-specific network-refusal check. Hosted CI
and macOS were not run. The configured gate does not cover the earlier
repository-wide Ruff, formatting and mypy diagnostics listed in
[KNOWN-ISSUES.md](KNOWN-ISSUES.md). They were not fixed here.

Current descendant role attribution needs a future observation with matching
PID birth identities and role metadata. The archival analysis cannot recover
missing metadata or establish present-day memory use. Sampling can miss brief
peaks. Candidate memory savings are unmeasured. The CPU fix's synchronous
accounting overhead is also unmeasured. The benchmark claims remain limited
to the recorded fixtures and environment.

Phase 5 and any implementation of a footprint candidate await a separate
decision. The original results, all failed receipts and earlier packages
remain historical. Confidence is 0.99 for the recorded gate and replayed
numbers. Role attribution and potential savings retain the stated limits.
