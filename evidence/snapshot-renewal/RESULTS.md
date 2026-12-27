# Snapshot runtime renewal • 13 December 2026

**PASS for the registered Linux/WSL parent-memory and worker-cleanup gate.**
The workload completed 300 seconds of warmup plus 1,800.071 measured seconds.
Every one of 557 sessions exercised a same-origin iframe and an open shadow tree.
The separate [static results](STATIC-RESULTS.md) cover the 18 original fixtures,
three held-out documents, failures before implementation and the product scan.

## Frozen source and protocol

- Commit `4c6a23c2f4cf6672072f33edc3343bdc2f622a89`
- Source SHA-256 `12b06d7b2106affe429b7f9595ed84819e115a07004eac85aa5579644c579c06`
- [Freeze manifest](freeze.json) SHA-256 `c22089f48d22115cabc6267ff964a068e9fe38143c56297dfa8606387ae913ba`
- Windows Git reported a clean checkout before and after. All 951 tracked files
  and the hash of 68 source files matched during [independent verification](post-run-verification.json).
  Output stayed outside the checkout until verification. Earlier receipts were
  preserved, including the prior failed runs.

[Criteria](MEMORY-CRITERIA.md) were committed before the run. The inherited
parent decision function is unchanged. The first measured minute's median
cleanup RSS sets B. None of the 30 minute minima exceeded B by more than 2%.
The final 15 minima had concordance 0.247619 and Theil-Sen slope 0 bytes/minute.
The joint failure rule requires concordance at least 0.6 and projected 30-minute
growth above 1% of B. The control was never subtracted. Neither run enabled
allocation tracing, allocation snapshots, forced collection or allocator trimming.

## Comparison with the two earlier untraced workloads

Prior columns are [historical measurements](../memory-production/RESULTS.md)
from e4854c8. The renewed workload adds a child document, shadow controls,
checks of nested text, actions and hidden content before fill and after click,
and external PSS sampling. These differences preclude a memory improvement claim.

| Metric | Short control | Renewal | Prior 1 | Prior 2 |
| --- | ---: | ---: | ---: | ---: |
| Measured seconds | 300.012 | 1,800.071 | 1,803.318 | 1,801.907 |
| Warmup seconds | 0 | 300 | 300 | 300 |
| Browser cycles including warmup | 0 | 557 | 573 | 592 |
| Scheduled samples | 31 | 211 | 211 | 211 |
| Median first-minute cleanup RSS in bytes | 43,491,328 | 85,471,232 | 86,564,864 | 86,552,576 |
| Maximum minute-minimum growth in bytes | 8,192 | 4,096 | 36,864 | 32,768 |
| Maximum minute-minimum growth | 0.018836% | 0.004792% | 0.042585% | 0.037859% |
| Final cleanup RSS in bytes | 43,499,520 | 85,475,328 | 86,601,728 | 86,589,440 |
| Late slope in bytes/minute | n/a | 0 | 0 | 1,365.333 |
| Signed concordance | n/a | 0.247619 | 0 | 0.847619 |
| Projected growth over 30 minutes | n/a | 0% | 0% | 0.047324% |
| Threads / descendants / fds / sessions at cleanup | 2 / 0 / 10 / 0 | 3 / 0 / 10 / 0 | 3 / 0 / 10 / 0 | 3 / 0 / 10 / 0 |
| Median measured cycle peak tree RSS in bytes | n/a | 1,296,240,640 | 1,291,724,800 | 1,291,583,488 |
| Maximum measured cycle peak tree RSS in bytes | n/a | 1,326,686,208 | 1,307,955,200 | 1,322,319,872 |
| Median measured cycle peak tree PSS in bytes | n/a | 635,852,288 | unavailable | unavailable |
| Eligibility | Shortened | PASS | PASS | PASS |

The [control](control/analysis.json) completed 75 idle cleanups with all 31
samples. Its first and last cleanups differed by 12,288 bytes. Its analyzer
returned exit 1 as expected for a short control with five minutes and 31 ticks.
The [workload](workload/analysis.json) had 479 cleanups in the measurement bins
and one final cleanup at 2,100.069 seconds. All 480 post-warmup counts matched.
Maximum scheduled lateness was 0.007180 seconds. The post-run [process check](post-run-process-check.json)
found zero of the 8,913 observed process identities still present and zero runner
cgroups. The check covers only identities captured in the peak samples.

## Complete process-tree samples

The [PSS stream](workload/pss.jsonl) records 557 complete peaks with 17 members
each, including the parent. All sums were checked against member bytes. Of
18,786 observations, 639 were incomplete and excluded. Overlapping read errors
included 2,081 FileNotFoundError, 4,525 ProcessLookupError and 355 NoSuchProcess.
No denied or malformed reads occurred. The [RSS stream](workload/samples.jsonl)
records 21,686 busy observations with seven interrupted process reads. RSS and
PSS maxima are selected independently. Each PSS peak also includes its paired RSS.

| Tree PSS statistic | Bytes | MiB |
| --- | ---: | ---: |
| First measured minute median | 635,902,464 | 606.444 |
| Last minute median including final cycle | 636,073,984 | 606.607 |
| Median of 480 peaks timestamped in the measurement window | 635,852,288 | 606.396 |
| Nearest-rank p95 | 637,612,032 | 608.074 |
| Maximum | 644,419,584 | 614.566 |

The analysis JSON also reports the median including warmup (635,825,152 bytes).
The external observer reads each member's smaps_rollup sequentially at phase
boundaries and approximately every 100 ms plus read time. PSS apportions shared
resident pages across mappings. External sharing, changing membership and peaks
between samples limit interpretation. No separate growth threshold was applied
to child memory. Previous untraced runs have no PSS baseline.

## Checks and reproduction

[Full Linux pytest](python.txt) passed 640 tests with seven skips in 1,219.80
seconds. Five are Windows-only, one opts into a performance comparison and one
is covered by the namespace integration job. The 200-worker receipt records
2 threads, 16 fds and 0 descendants throughout. Three regenerated test files
are in current-test-receipts. All 708 indexed earlier evidence files matched
saved hashes before freeze. [Ruff and mypy](static.txt) passed after annotating
two benchmark lists. [Cargo](rust.txt) passed formatting, all-target/all-feature
locked Clippy with warnings denied, 22 locked tests and the release build.
The initial Clippy command printed an incremental-cache lock warning. Repeating
with CARGO_INCREMENTAL=0 [passed without warnings](clippy-no-incremental.txt).

Use [verify.sh](verify.sh) for the check commands. On a clean Windows checkout,
run `python -m benchmarks.phase2.memory_gate freeze ../new-run/freeze.json`
with a fresh sibling directory already created. From that checkout in WSL run
`bash evidence/snapshot-renewal/run-pair.sh /absolute/path/to/new-run` as the
observer with access to descendant smaps_rollup. The delegated wrapper drops
the workload to the regular account and keeps the 256-task setting. The run used
Python 3.14.4 on Linux 6.18.58.1-microsoft-standard-WSL2. Copy verify_frozen.py
and post_check.py to the external folder and run them with Windows and WSL Python
respectively before copying data into the checkout.

Hosted CI, macOS, Windows browser isolation and a native Rust soak were not run.
Concurrent or indefinitely long sessions and arbitrary sites remain outside this
single workload. Release status remains NOT_PRODUCTION_READY.
