# Verification follow-up · December 16, 2026

## Windows milestone

All six requested Windows checks passed with zero skips in 2.29 seconds.
The [environment](windows/environment.json), [pytest log](windows/windows.txt)
and [JUnit](windows/windows.xml) identify the native Windows run against the
current checkout. No package was installed or upgraded.

The run covers the five Windows-specific tests skipped by the Linux gate
and the non-Linux host-network refusal check. The kernel denied excess memory
and child-process creation. Closing the session or aggregate Job Object
terminated the test worker and child. Fidelity rejected unsupported launch
before starting Playwright. This verifies these bounded contracts and does
not implement or prove Windows browser support.

The existing Python 3.12.10 environment uses pytest 9.1.1, psutil 7.2.2,
Playwright 1.62.0, tiktoken 0.12.0 and BeautifulSoup 4.14.3. It differs from
the prepared Linux environment. Pytest reported an unknown asyncio config
option, and an installed requests dependency warning appeared before the
test output. Both warnings are preserved. The tests did not require async
pytest fixtures or outgoing page requests. This was a targeted platform run.
The previous 699-pass Linux receipt and its seven skips remain historical.

## Opt-in MCP comparison milestone

The existing [comparison](mcp/comparison.json) passed in 66.87 seconds with
zero errors. All 12 workflows verified, six per runtime. Each summary uses
five runs after its recorded initial warmup, alternating execution order.
Every run verified navigation, snapshot, fill, click, evaluated JavaScript
state and explicit close. This closes the opt-in check skipped by the full
Linux suite. [JUnit](mcp/comparison.xml) and [hash verification](mcp/verification.json)
are preserved separately from the historical gate.

| Metric | Python median [minimum, maximum] ms | Native median [minimum, maximum] ms |
| --- | --- | --- |
| MCP initialization | 1588.781 [1528.648, 3050.335] | 11.052 [9.814, 12.852] |
| Owned form workflow | 4058.244 [3767.373, 4380.674] | 3562.930 [3251.626, 3736.804] |
| Complete server lifetime | 6174.858 [5868.483, 8105.446] | 3674.208 [3400.808, 3838.902] |

These are descriptive observations on one tiny form with forced Chromium,
fresh server/session and concurrency one. Implementations and metadata differ.
The benchmark did not profile the runtime limiter, so performance attribution
is inconclusive. The workflow median gap is smaller than the larger within-arm
range. No general-web, language-only speed or API-parity claim follows.
The SHA-256 of the existing native release binary is
`92f77bc5e777d81f734d05ca6f0784cb67a9555f1401f6a8e899279a070898f9`.

## CPU-accounting overhead milestone

The five alternating before/after rounds completed 310 successful public SDK
navigations with 310 observed server requests. All results passed independent
real-token audits and normalized output equivalence. There were zero product
errors and zero remaining workers or cgroups.
[Raw observations](cpu/raw.jsonl.gz), [summary](cpu/summary.json),
[profile](cpu/profile.txt) and [verification](cpu/verification.json) are retained.

| Metric | Before median [minimum, maximum] | After median [minimum, maximum] | Result |
| --- | --- | --- | --- |
| Cold SDK call ms | 645.410 [608.022, 785.969] | 652.886 [467.302, 817.973] | Within spread |
| Launch to first result ms | 911.031 [862.016, 1230.706] | 949.716 [643.560, 1122.610] | Within spread |
| Warm SDK call ms | 11.819 [10.979, 13.194] | 11.739 [7.654, 12.534] | Within spread |
| Resource check microseconds | 218.701 [147.334, 258.429] | 294.675 [135.873, 297.893] | Within spread |

Each warm value is the median of 30 navigations in one fresh SDK process.
Each micro value is the median of seven 500-check batches against real
cgroup files with the watchdog active. The before source is 8b61d1a and the
after product is c78c3f7. Both exports and the existing venv are on Linux
storage. No protection was disabled for the comparison. Launch time includes
wrapper setup, interpreter imports and an identical source-provenance read.
The SDK call measurement starts immediately before fetch and excludes those
earlier steps. This is one static loopback document at concurrency one.

The added CPU reads have measurable execution cost in the separate profile,
but the paired experiment establishes no latency change beyond spread. In
50 profiled warm calls, the parent recorded 100 resource checks taking
74.279 ms cumulatively, including 31.635 ms in the CPU helper across 108
recorded calls. The full profiled interval was 794.022 ms. Profiled thread
and blocking call times overlap and must not be added. Pipe waiting and
SDK telemetry are also visible. The profile covers the parent process and
does not attribute worker, tokenizer or server execution. No runtime-wide
limiter or general performance effect is inferred.

The initial separate profile failed to write its output because the root
observer created the directory. This was a harness permission failure after
all ten timing runs completed. The corrected harness gives the unprivileged
workload ownership, re-audits the saved timing rows and reruns only the
untimed profile. Both failure and recovery logs are preserved. No measured
latency observation was retried or discarded.

## Current process-role and memory measurements

The new Linux observations completed all 18 registered cells and 378
navigations across forms-ssr, same-frame-ssr and Angular. Each cell used one
cold request and 20 warm requests in a fresh direct engine or supervised SDK
session, with three rounds and alternating execution order. All 1,664 memory
samples were complete, covering 22,917 individual process readings. Every
cell closed without a remaining child or wrapper cgroup.

The [breakdown](roles/BREAKDOWN.md) retains all roles and individual members
of the actual median peak tree for each fixture and mode. Each member's
executable, arguments, parent, birth identity, namespaces, PSS and RSS were
captured together. The Linux product source digest is
`7d39bde0a0c6f4a123b9dde5c7cbb4e705200a34c9a8134507adb2e38fe526cc`,
matching the after export used by the CPU experiment.

| Fixture | Direct median [minimum, maximum] MiB | SDK median [minimum, maximum] MiB | Processes direct / SDK |
| --- | --- | --- | --- |
| forms-ssr | 587.786 [586.227, 589.609] | 639.296 [638.646, 641.787] | 15 / 17 |
| same-frame-ssr | 612.913 [609.186, 613.521] | 658.383 [655.937, 665.671] | 15 / 17 |
| angular | 928.554 [925.512, 951.576] | 946.906 [940.147, 952.512] | 15 / 17 |

These are sampled peak PSS totals. Sequential reads may miss brief peaks.
The profiler was off during these observations. The same existing browser
flags, namespace launcher, pinned broker and resource enforcement remained
active. Load observations are retained per cell. The same host reported
12 logical CPUs in the CPU experiment, although the role summary did not
independently record that count.

In the representative direct forms-ssr tree, the Python parent used
81.021484 MiB, the Playwright Node driver 123.371094 MiB, three renderers
152.606445 MiB and the browser main process 103.501953 MiB. The complete
role table includes both namespace helpers, both crash handlers, both
zygotes, the network and storage services and GPU process. The SDK trees
also include the supervised Python worker and cleanup guardian. All 288
members across the 18 retained peak trees have evidence-supported roles.
These new observations cannot identify the historical December 13 PIDs
and establish no removable memory savings.

The original classifier left the Playwright driver unknown because its
process name was `node-MainThread`. A failing-first test reproduced that
case. The corrected classification uses the saved Node executable and
Playwright driver arguments. Original labels and the observed collection
harness remain in the archive. The correction did not rerun a workload.

Independent replay also found one startup sample named `chromium` whose
executable was `/usr/bin/dash`, running AeroBrowse's generated launcher.
The original classifier had labelled it as the browser main process.
The [initial replay failure](validation/offline-replay-initial.txt) is
preserved. A new [failing test](validation/launcher-classifier-red.txt)
reproduced the mistaken role. The classifier now records this shell as
an AeroBrowse launch script. All four classifier tests then passed.
The raw sample, historical classification and peak measurements are intact.
All 12,104 readings of the actual browser executable used private network
and mount namespaces. This sample check does not replace the product's
full isolation and egress gate.

## Separate Python allocation profile

The [allocation observation](allocations/allocations.json) traced the direct
engine parent on forms-ssr, starting before engine import. The harness
checked success, expected form text and hidden-marker exclusion on 21
navigations, then observed zero remaining children after close.

| Stage | Current Python bytes | Peak traced bytes | Tracer overhead bytes |
| --- | --- | --- | --- |
| After engine import | 6,514,549 | 6,629,654 | 3,826,832 |
| After first fetch | 38,725,206 | 39,187,468 | 26,349,808 |
| After 21 fetches | 38,732,890 | 44,870,094 | 26,362,384 |
| After close | 38,278,291 | 44,878,770 | 26,243,856 |

At the 21-request snapshot, the largest filename-attributed live allocations
were frozen import machinery at 15,149,287 bytes, `tokens.py` at 8,055,818
bytes, `base64.py` at 3,952,996 bytes, other frozen import machinery at
1,496,939 bytes and Playwright validator primitives at 1,298,724 bytes.
These observations identify investigation candidates. They do not show
retained objects are unnecessary, establish a leak or measure a reduction.

Tracemalloc covers Python allocations in this parent. It cannot attribute
native tokenizer, Node or Chromium allocations. Its overhead is reported
separately. These bytes must not be added to the untraced PSS observations.
The allocation harness did not retain page outputs or a source digest at
start and end. Independent token or scorer replay for those 21 calls is
therefore unavailable. At archival, the Linux source digest matched the
role experiment. The [verification](allocations/verification.json) records
these limits explicitly.

## Validation and remaining access gaps

The [independent Node replay](validation/offline-replay.json) checked 75
receipt hashes, all 1,664 process samples, all 18 peak selections, six
median/range summaries, role assignments, namespaces and all 378 request
scores against the fixture truth. The separate
[Python audit](validation/token-score-replay.json) recomputed exact token
counts on 378 process-probe outputs and 310 CPU-probe outputs. It also
replayed CPU output equivalence, all eight arm/metric summaries and the
Windows, MCP and classifier JUnit counts. No browser or timing workload
was repeated for these checks.

The five maintained Python evidence scripts passed Ruff and formatting
from the repository root. The frozen observed harnesses retain the bytes
used for collection and are not reformatted. The earlier
[Phase 4 replay](validation/historical-footprint.txt) passed again,
including all 27 original comparison files and 14 recovery receipts.
The product, regular tests, browser arguments, launch scripts, locks and
isolation code are unchanged from c78c3f7. The full historical gate remains
699 Python passes with seven recorded skips and 22 Rust passes. Its seven
applicable skipped checks now have separate passing follow-up receipts.
The 18-minute full suite was not repeated for these evidence-only changes.

Read-only [platform inspection](platforms/access.json) found successful main
CI runs 48467481487 and 48467318508 at other revisions. GitHub returned
HTTP 422 for local checkpoint 1e0df46 because that commit is unavailable
on the remote. The no-push constraint prevents a hosted checkout of these
local changes. A main-branch result cannot verify this continuation.

The inspected SSH directory contains only `known_hosts`, with no SSH
configuration. No macOS or remote-host environment setting was found.
The available WSL kernel is Linux. No usable macOS runtime was established
through these checks. This is a bounded access inspection, and macOS
validation remains unavailable.

Phase 5 remains deferred by the user's decision to finish verification and
measurement gaps first. No footprint reduction was implemented. All
original results, failed receipts and the earlier evidence package remain
preserved. The earlier repository-wide diagnostics in
[KNOWN-ISSUES.md](../KNOWN-ISSUES.md) remain outside this continuation.
