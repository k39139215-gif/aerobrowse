# M2 result and mandatory stop · December 16, 2026

**NO-GO.** Eight of eleven registered compatibility cases passed. React,
Vue and Angular failed. The [matrix exit receipt](m2.exit) is 1 and the
[saved summary](summary.json) records the same failures. Criterion 1 in
[the committed protocol](../PROTOCOL.md) requires a stop here. M3 and M4
were not started. No engine or fixture workload was retried after this gate.

| Case | Required strings found | Required actions found | Result |
| --- | --- | --- | --- |
| React CSR | 0/5 | 0/6 | FAIL |
| Vue CSR | 0/5 | 0/6 | FAIL |
| Angular CSR | 0/5 | 0/6 | FAIL |
| Forms SSR | 7/7 | 7/7 | PASS |
| Forms CSR | 7/7 | 7/7 | PASS |
| Lazy SSR | 2/2 | 1/1 | PASS |
| Lazy CSR | 2/2 | 1/1 | PASS |
| Routing SSR | 2/2 | 1/1 | PASS, including transition |
| Routing CSR | 2/2 | 1/1 | PASS, including transition |
| Tables SSR | 10/10 | 0/0 | PASS, 12/12 table cells |
| Tables CSR | 10/10 | 0/0 | PASS, 12/12 table cells |

The eight accepted initial cases contain all 42 required strings, 18
required actions, 24 registered table-cell checks and four action-state
checks. Both routing transitions retained the required details text and
URL. The three framework cases each lack the registered disabled-action
state as well. Framework interactions were not established.

The accepted initial and transition outputs have zero leaks across 60
per-output hidden-marker checks. Three more checks on failed framework
outputs also found no markers, but those empty required results cannot
establish framework hidden-content exclusion. The all-case 100 percent
exclusion criterion therefore remains unproven.

React raised an invalid `instanceof` operand error after absent DOM reads.
Vue raised a missing `SVGElement` reference. Angular logged a missing
`performance` reference and returned none of the required content. The
[observed API inventory](OBSERVED-APIS.md) distinguishes exceptions from
optional reads and internal bookkeeping. It is a lower bound on observed
requirements. Angular's page `success` flag was misleading and is preserved
as a limitation. The independent scorer still failed that row.

The experiment adds an owned C bridge and bounded DOM facade under
`experiments/engine_spike`. It embeds QuickJS, executes classic scripts,
drains promise jobs and timers, dispatches events, supports minimal fetch
through SafeTransport, and serializes through the existing SemanticPruner
and exact tokenizer. Selectors, HTML parsing and DOM behavior are partial.
Timer deadlines in the facade use `Date.now()`, while the host's overall
drain timeout uses a monotonic clock. The facade therefore did not fully
implement the registered monotonic scheduling design. No production
sandbox or independent replacement extractor is demonstrated.

The [pre-matrix preflight](pre-matrix-checks.txt) records 53 tests passed
and one skipped in 7.35 seconds. It includes arena, runtime and owned
network tests plus existing security, pool, DNS-pinning and verified-TLS
tests. The skip is the existing Linux namespace integration-job check.
The positive fetch test verifies the server's observed request list.
Default loopback navigation and fetch are blocked. A redirect from the
allowed server to disallowed `127.0.0.2` is blocked. These observations
cover the tested transport paths and do not establish containment against
a compromised native engine or every possible traffic mechanism.

The [red receipt](red.txt) records missing runtime-module collection before
implementation. The initial syntax errors and diagnostic-label regression
remain in [first-tests.txt](first-tests.txt) and
[initial-green.txt](initial-green.txt). Four focused tests subsequently
passed. The network tests were added after bridge implementation and
have no demonstrated failing-first run. Do not claim complete test-first
coverage. The final C bridge build succeeded with unused-parameter
warnings in the public QuickJS header, retained in
[build-host-final.txt](build-host-final.txt).

The [offline replay](verification.json) recomputes all eleven scores and
both transitions without executing the engine. It audits canonical JSON
and Markdown token counts for ten accepted outputs, plus the available
counts for three rejected outputs. Failed outputs remain rejected. Original
serialized HTML was not retained, so original-token counts could not be
independently recounted. Reduction checks use the recorded denominator.

All six frozen input hashes match, including the three unmodified framework
bundles from the preceding verification export. The 73-file product and
benchmark source fingerprint matches the recorded run. All eleven
experiment source files match the retained Linux snapshot byte for byte.
Seventeen archived receipts match the Linux originals. Each fixture stderr
file is empty. [capture.json](capture.json) retains file hashes and original
timestamps. [scope.json](scope.json) verifies unchanged product, fixture,
configuration, historical-result and registered/M1 paths.
The final offline replay produced identical verification and API JSON in
a separate output directory. Scoped Ruff and formatting passed for all
eleven maintained Python files, including the two closeout helpers, in
[closeout-ruff.txt](closeout-ruff.txt) and
[closeout-format.txt](closeout-format.txt). An initial closeout import-order
lint failure remains in [closeout-ruff-initial.txt](closeout-ruff-initial.txt).
The new output directory initially needed the experiment owner's Linux
account. Correcting that output ownership context and the audit import
ordering changed no engine source or recorded workload result.

One post-run process/cgroup observation found zero matching experiment
processes, zero wrapper cgroups and zero observation errors. This does not
replace the registered 200-cycle lifecycle test.

Registration commit `974416b` was made at 22:11:25 IST. The M2 summary was
written at 22:43:31.751461 IST on December 16. Elapsed wall time was
32.1125 minutes. The assistant selected the 90-minute active implementation
timebox. No active-work timer was instrumented, so exact active minutes
are unknown. The registered stop occurred before the wall-time bound
reached 90 minutes. Archiving and offline closeout continued afterwards.

| Registered criterion | Evidence at stop |
| --- | --- |
| Eleven-case compatibility | FAILED, 8/11 |
| Hidden exclusion on every registered case | Limited to accepted outputs, framework cases unproven |
| One process and peak PSS below 100 MiB | UNMEASURED for page workloads |
| Cold navigation below 300 ms | UNMEASURED |
| Policy and DNS-pinned traffic | Focused owned checks passed, universal containment unproven |
| 200 clean open/close cycles | UNMEASURED |

Remaining known work includes three failing framework bootstrap paths and
their eighteen absent actions, complete framework interactions, the
unimplemented M3 content boundaries, and M4 in full. The observed errors
provide a lower bound, with later errors masked. This evidence cannot
support a credible calendar estimate for closing that long tail. A
production-engine delivery estimate is unknown. The NO-GO applies to this
prototype and registered timebox. It does not establish that a complete
engine is impossible.
