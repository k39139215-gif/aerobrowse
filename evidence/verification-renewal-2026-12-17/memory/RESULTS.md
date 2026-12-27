# Current-source Python memory renewal · December 17, 2026

The current-source full-duration Python parent-memory and worker-cleanup gate
passed. After 300 warmup seconds, the workload ran for 1,800.806 measured seconds
and completed 586 create/navigate/fill/click/verify/close cycles in total. All
cycles exercised a same-origin iframe and open shadow tree. Product code and
dependencies are unchanged.

The [protocol](PROTOCOL.md) retained the existing snapshot-renewal timing,
thresholds and harness. Run output stayed external at
/var/tmp/aero-memory-renewal-20261217 until verification. A hidden Windows
wsl.exe launcher kept the Linux job alive. The [freeze](run/freeze.json) records
b08cb393a49809bd8657b52d86db863d7117a6c3 and 1,489 tracked file hashes.
All matched after execution. The 74-file product/benchmark source fingerprint
is 48b51851a73af9f5ff070019e1e6abc7192d78004bada191a49e7a7c2164a94a.

| Metric | Diagnostic control | Full workload |
| --- | ---: | ---: |
| Warmup seconds | 0 | 300 |
| Measured seconds | 300.014 | 1,800.806 |
| Browser cycles including warmup | 0 | 586 |
| Scheduled parent samples | 31 | 211 |
| Maximum scheduled lateness in seconds | 0.006107 | 0.010832 |
| Cleanup rows | 75 | 586 |
| Post-warmup cleanups including final | 75 | 504 |
| First measured minute median RSS in bytes | n/a | 82,006,016 |
| Maximum minute-minimum growth in bytes | n/a | 4,096 |
| Maximum minute-minimum growth | n/a | 0.004995% |
| Late slope in bytes per minute | n/a | 0 |
| Signed concordance | n/a | 0 |
| Cleanup threads / descendants / fds / sessions | 2 / 0 / 10 / 0 | 3 / 0 / 10 / 0 |
| Gate eligibility | Short control | PASS |

The control returned runtime exit 0 and expected analyzer exit 1 for shortened
duration, missing minutes and sample coverage. The full workload returned runtime
and analyzer exit 0. Its final cleanup at 2,100.791 seconds also matched.
All 30 measured minute minima passed the inherited 2% magnitude rule, and the
late trend passed the inherited joint concordance and projected-growth rule.
No control subtraction, tracing, forced collection or allocator trimming ran.

The external PSS observer recorded a complete peak for every cycle with 17
members each. It made 18,742 observations, excluding 691 incomplete observations
with process-exit races. Overlapping error counts were 4,492 ProcessLookupError,
1,647 FileNotFoundError and 247 NoSuchProcess. No denied or malformed reads
occurred. For the 503 peaks timestamped within the measured interval, median PSS
was 630,213,632 bytes, p95 was 631,836,672 and maximum was 637,126,656. Median
sampled tree RSS was 1,290,395,648 bytes. PSS and RSS peaks are selected separately.

Independent [replay](run/verification.json) recomputed thresholds, coverage,
PSS sums and cleanup. None of 9,377 observed process identities remained and
no runner cgroup remained. The [archived-copy replay](archive-replay.json) also
passed all fourteen saved data-file hashes and recomputed the result.

All 21 existing memory-harness tests passed in 16.47 seconds through the
delegated Linux wrapper. The new replay script passed Ruff and formatting.
This one current-source observation renews the later snapshot protocol. The
older two independent replication runs remain separate historical results.
Differences in sources and host conditions do not support a memory-improvement
claim. Concurrent sessions, indefinite stability and native Rust remain outside
this Python workload. Sequential sampling can miss brief peaks.
