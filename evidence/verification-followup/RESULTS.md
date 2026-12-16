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

The registered process-role and allocation measurements remain pending.
Phase 5 has not started. No product, browser flag or isolation change.
