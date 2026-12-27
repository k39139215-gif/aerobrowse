# Linux cold-start amendment · December 16, 2026

[All rounds, quality counts and comparisons](MATRIX.md) · [Protocol](PROTOCOL.md) · [Raw responses](results.jsonl.gz) · [Audit](audit.json) · [Original December 13 results](../RESULTS.md)

**STOPPED after the post-run gate failed.** The cold measurement completed,
but the full Python suite reported one startup resource-limit failure.
Phase 4 did not start. The gate failure remains unresolved.

All 252 cells completed one successful cold request with clean exit and no
unresolved descendants or cgroups. This covers 21 pages, three rounds and
four configurations. Zero warm calls ran. The source, framework dependencies
and Python runtime were on Linux storage. The same Obscura 0.2.9 binaries
and original scoring criteria were used.

## Observed cold times

Each median covers 63 cold cells. The range covers all 63 observations.
Use the per-fixture three-round ranges in the matrix for comparisons.

| Configuration | Median ms | Minimum–maximum ms | Original median ms |
| --- | --- | --- | --- |
| AeroBrowse Turbo | 416.034 | 385.206–759.158 | 930.305 |
| AeroBrowse Fidelity | 1,828.055 | 1,548.705–4,089.130 | 3,098.186 |
| Obscura default | 51.638 | 34.024–670.200 | 84.624 |
| Obscura networkidle0 | 552.602 | 536.543–1,113.630 | 580.431 |

The original checkout ran from /mnt/c. This amendment uses Linux storage, a
later product revision and a different observation window. All four medians
changed. These cross-run differences cannot identify a Phase 3 optimization
effect. The alternating controlled before/after experiment in
[Phase 3](../../cold-start/RESULTS.md) established no cold-fetch change outside
its observed spread.

## Remaining gap

| Pair | Wins / losses / within spread / ties | Difference between aggregate medians | Ratio of aggregate medians |
| --- | --- | --- | --- |
| Turbo vs default | 0 / 19 / 2 / 0 | 364.396 ms higher | 8.06× |
| Turbo vs networkidle0 | 17 / 0 / 4 / 0 | 136.568 ms lower | 0.75× |
| Fidelity vs default | 0 / 20 / 1 / 0 | 1,776.417 ms higher | 35.40× |
| Fidelity vs networkidle0 | 0 / 20 / 1 / 0 | 1,275.453 ms higher | 3.31× |

The counts apply the original spread rule separately to each page. The ratios
describe aggregate medians and carry no spread classification themselves.
Turbo still loses to default on 19 pages. Fidelity still loses to both
Obscura configurations on 20 pages. Turbo is lower than networkidle0 outside
spread on 17 pages, with four inconclusive comparisons. Every per-page loss
and observation appears in the matrix.

## Returned work

On the 18 original fixtures, the 54 initial responses per configuration gave
these totals. No ready-selector wait or extra snapshot was added.

| Mode | Required found / expected | Excluded / checks | Correct / returned / expected actions | Cells matched / checks |
| --- | --- | --- | --- | --- |
| Turbo | 90/228 | 282/282 | 42/42/144 | 36/72 |
| Fidelity | 228/228 | 282/282 | 144/144/144 | 72/72 |
| Default | 204/228 | 144/282 | 114/120/144 | 0/72 |
| networkidle0 | 210/228 | 144/282 | 120/126/144 | 0/72 |

Fidelity returned the 250 ms delayed content on all six applicable cold
responses in this run. The original full comparison missed it on every
attempt. This is an observed timing-dependent output difference between runs.
It does not establish general dynamic-page readiness. Turbo still misses
client-rendered, embedded, shadow and delayed content. Obscura still returns
prohibited hidden content and loses expected actions. Its table score uses
the unchanged adapter, whose original sensitivity analysis remains relevant.
Zero matched structured cells does not mean that the table text is absent.

Every mode found 30/30 required strings and 3/3 expected actions on the three
held-out pages. Turbo excluded 9/9 prohibited checks. Fidelity and both Obscura
configurations excluded 6/9. Fidelity returned visible same-origin sponsor
text on all three article-ad responses, failing the preserved original
oracle. The separate [origin amendment](../../ad-frames/RESULTS.md) explains
that policy. Both Obscura configurations returned the hidden survey draft
on all three long-report responses.

## Verification and limits

The [failing-first harness check](red.txt) failed because run_cell had no
cold_only option. The [focused rerun](focused.xml) passed nine tests, including
actual one-request and default 21-request workers, scoring, timeout cleanup
and spread rules. The post-change full gate is recorded below.

| Full gate | Result |
| --- | --- |
| [Python](gate/python/python.txt) and [JUnit](gate/python/python.xml) | 695 passed, 7 skipped, 1 failed, 0 errors in 1,089.08 seconds. |
| [Static checks](gate/static/static.txt) | Ruff passed, 128 files formatted, 24 product and 11 benchmark files passed mypy. |
| [Rust](gate/rust/rust.txt) | Cargo fmt, strict locked all-target all-feature Clippy and all 22 tests passed. |

`tests/runtime/test_reliability_gates.py::test_cpu_exhaustion_during_startup_returns_resource_limit`
expected `WORKER_RESOURCE_LIMIT` for a 0.001-second startup CPU budget. The
snapshot returned `NO_ACTIVE_PAGE` instead. This test passed in the earlier
Phase 3 gate and failed in this later full run. Its cause and reproducibility
have not been established. No retry or fixture change was used to clear it.
The [failure trace](gate/summary.json) is preserved, and work stopped before
Phase 4 in accordance with the failed-gate rule.

The [source record](source.json) identifies the unchanged binary hashes,
oracles, builds, interpreter, Node and source digest. The runner checked
these inputs again after the last cell. All raw scores replayed through the
original scorer. [Verification](verification.json) also checked all 27 original
head-to-head files against their saved revision. The run used the registered
rotation and no failed product
observations were retried. Obscura was used only as a black-box binary.

Returned work differs across modes, as does SDK versus MCP transport. Cold-only
memory samples cover a shorter process lifetime than the original warm run.
This amendment makes no new warm-performance or general-web claim. The three
rounds and descriptive spread rule provide no statistical confidence interval.
The original report, matrix, raw stream, protocol and navigation evidence
remain intact. No push, merge, hosted CI or macOS run.
