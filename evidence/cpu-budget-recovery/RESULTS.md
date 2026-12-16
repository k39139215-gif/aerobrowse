# CPU-budget gate recovery · December 16, 2026

The failed Phase 3b acceptance gate is recovered. The complete saved gate passed
with 699 Python tests passing, seven skipped and zero failures or errors.
All 22 Rust tests and the configured static checks passed.
The original [Phase 3b failure](../head-to-head/cold-2026-12-16/gate/summary.json)
and its benchmark observations remain preserved.

## Cause and correction

CPU accounting previously ran only in the 100 ms background watchdog. The
synchronous resource checks inspected the watchdog's recorded error without
reading current CPU consumption. A worker could finish startup and return
`NO_ACTIVE_PAGE` between watchdog samples despite exceeding its 0.001-second
budget. Holding only watchdog scheduling reproduced the missing enforcement
with real workers, cgroups and kernel CPU counters.

`ProcessWorker` now reads cumulative group CPU at the READY handshake and the
existing dispatch and response boundaries. Exhaustion records and raises
`WORKER_RESOURCE_LIMIT`. Unavailable accounting records and raises
`WORKER_RESOURCE_ACCOUNTING_FAILED`. The watchdog uses the same accounting
helper and retains its in-flight group termination. Existing session cleanup
retires the worker after either error.

The CPU limit, watchdog interval, browser flags, namespace isolation and network
policy retain their existing values and behavior. No dependency or pickle
cache was added. This change adds synchronous accounting reads for supervised
workers. Its latency cost was not benchmarked.

## Failing-first evidence and full gate

| Check | Observed result |
| --- | --- |
| [Original-code regressions](checkpoint-2026-12-16/red.txt) | All three new tests failed in 4.19 seconds. |
| [Focused verification](checkpoint-2026-12-16/focused.txt) | 13 passed, five deselected in 9.45 seconds. Includes the original failure and existing CPU descendant checks. |
| [Full Python log](checkpoint-2026-12-16/gate/python/python.txt) and [JUnit](checkpoint-2026-12-16/gate/python/python.xml) | 706 collected, 699 passed, seven skipped, zero failures or errors in 1,095.67 seconds. |
| Original startup regression | Passed in 0.169 seconds in the full suite. |
| [Static gate](checkpoint-2026-12-16/gate/static/static.txt) | Ruff passed, 129 files formatted, mypy passed for 24 product and 11 benchmark files. |
| [Rust gate](checkpoint-2026-12-16/gate/rust/rust.txt) | Cargo fmt, strict locked all-target all-feature Clippy and 22 locked tests passed. |
| [Lifecycle receipt](checkpoint-2026-12-16/regenerated/leak-200.json) | All 200 observations had two threads, 16 descriptors and zero descendants. |

The three new tests cover exhausted startup before the next watchdog sample,
accounting loss before dispatch, and CPU exhaustion while an owned HTTP
response waits. The last test consumes over two real CPU seconds in a child
attached to the session cgroup, then verifies rejection and worker cleanup.
They delay only watchdog scheduling. They retain actual accounting and workers.
The focused run overlaps the full suite and is not an additional unique count.

The seven skips cover five Windows-specific checks, the opt-in MCP runtime
comparison and the host-specific network-refusal check. Hosted CI and macOS
were not run. The gate uses the existing delegated Linux runner and supported
256-task setting. Earlier repository-wide diagnostics remain outside the
configured gate scope in [KNOWN-ISSUES.md](../KNOWN-ISSUES.md).

## Provenance and preserved results

The [verification record](checkpoint-2026-12-16/verification.json) checks 1,189
baseline archive files against the disposable Linux export. Only `runtime.py`
and three expected generated evidence files changed materially. Two fixture
JSON files differed only in line endings. The new regression file and runtime
matched the Windows checkout byte for byte. The 73-file source digest remained
`210937171d89ec893a7803fed73fbaf159ee1d5d9f3cea7bcd6545448bd1e91f`
through the gate. The export has no Git metadata, so its revision is explicitly
unavailable. The baseline archive identifies commit `8b61d1a`.

The [driver and timestamps](checkpoint-2026-12-16/gate-driver.log) show one
complete sequential static, Rust and Python run. Generated namespace, tmpfs
and lifecycle receipts are archived here without replacing historical files.

The 252 Phase 3b cold cells used the direct engine. This recovery changes
supervised worker accounting. I retained the existing cold observations and
did not repeat that benchmark to clear a runtime acceptance failure. No new
performance claim follows from the passing gate. Phase 4 can now proceed
with analysis of the existing PSS data only.
