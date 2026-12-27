# First navigation and token accounting · 13 December 2026

[Criteria](CRITERIA.md) · [21-page comparison](MATRIX.md) · [New responses](results.jsonl.gz) · [Prior responses](../head-to-head/results.jsonl.gz)

Direct Python Fidelity recovered 128 missing strings and 128 missing actions on
18 owned pages. The late updates took longer and one held-out exclusion got worse.
Each version made 63 requests per page across three rounds, one cold plus 20 warm
per round. All 1,323 requests per version succeeded. No survivor or wrapper
cgroup remained after any cell. Neither arm used an extra readiness selector.

| Checks across requests | f2274a1 | a430af6 |
| --- | ---: | ---: |
| Original required strings | 4,660/4,788 | 4,788/4,788 |
| Original correct actions | 2,896/3,024 | 3,024/3,024 |
| Original prohibited strings excluded | 5,922/5,922 | 5,922/5,922 |
| Original table cells | 1,512/1,512 | 1,512/1,512 |
| Held-out strings | 630/630 | 630/630 |
| Held-out correct actions | 63/63 | 63/63 |
| Held-out exclusions | 135/189 | 126/189 |

All returned actions matched. The two delayed pages each recovered 63 updates
and the server-rendered same-origin frame recovered two. The visible sponsor
frame on article-ad appeared 54/63 times before and 63/63 after. Every appearance
fails its static exclusion oracle. No change to the oracle or ad-specific rule.

| Median across 63 cells | Before | After | Losses / within noise / ties |
| --- | ---: | ---: | ---: |
| Cold ms | 3,098.186 | 2,974.836 | 0 / 21 / 0 |
| Warm ms | 119.690 | 102.011 | 2 / 19 / 0 |
| Peak tree PSS MiB | 575.871 | 583.564 | 2 / 19 / 0 |
| Maximum processes | 15 | 15 | 0 / 0 / 21 |

Warm medians rose on lazy-ssr (80.505 → 328.669 ms) and lazy-csr (119.690 →
328.527 ms). Peak PSS rose outside the registered spread on routing-ssr
(566.917 → 576.161 MiB) and light-ui (557.085 → 559.037 MiB). All 4,731 prior
and 4,659 new memory samples were complete. Host load differed between runs.
There is no supported general browser speed or memory improvement here.

## Direct Turbo fetch on 400 buttons

The [alternating experiment](tokens.json) used six fresh isolated interpreters,
a neutral working directory, a 21,042-byte loopback document and bundled
cl100k_base with tiktoken 0.14.0. Each median includes 11 calls after warmup.
Each process then instrumented one extra untimed request. Each request was
independently re-encoded and checked for exact bytes, tokens and stable output
apart from elapsed time, URL, session and the corresponding output measurement.

| Round | Order | Before ms | After ms |
| --- | --- | ---: | ---: |
| 1 | before, after | 60.245 | 37.498 |
| 2 | after, before | 59.467 | 39.965 |
| 3 | before, after | 57.909 | 36.690 |

Median of medians fell from 59.467 to 37.498 ms (36.94%) on this document,
outside the [range rule](../head-to-head/CRITERIA.md). Each instrumented fetch
used four encodes and one version lookup before, three encodes and zero lookups
after. Both experiments used the direct engine. The public supervised SDK and
MCP add their own worker and transport costs.

## Verification and limits

Windows Git [verified](post-run.json) all 1,006 tracked files on the clean
[freeze](freeze.json) after measurement. The Linux run checked the same source
hash and [six fixture hashes](source.json). From the checkout root, use the
Linux environment described in the parent comparison. The archived matrix.py,
tokens_bench.py and short.py accept an external results directory with the
freeze manifest. The token comparison also requires the baseline aerobrowse
package under before/ with the original bytes. To replay from this archive run

env PYTHONDONTWRITEBYTECODE=1 python evidence/navigation/analyze.py evidence/navigation /tmp/aero-new-matrix.md

The [shortened run](shortened/analysis.json) lasted 30 seconds of warmup and
121.56 measured seconds without tracing. All 32 iframe and shadow cycles had
complete PSS coverage, with median peak 606.67 MiB and maximum 613.20 MiB.
The 25 in-window cleanups had 3 threads, 10 fds, zero children and zero sessions.
The two minute minima imply 0.00478% maximum growth against warmed RSS. The
analyzer rejected shortened duration, missing minutes and sample coverage.
The [previous 30-minute pass](../snapshot-renewal/RESULTS.md) predates this runtime.

[Initial](before.xml), [expanded](controls-before.xml) and [warmed timing](timing-warm-before.xml)
regressions preceded the fixes. The earlier [timing attempt](timing.xml) included
startup. [Focused](focused.xml) tests passed 25/25. [Full pytest](python.txt)
passed 657 with 7 skips including an opt-in experiment and platform-specific tests.
The [200-cycle check](current-test-receipts/leak-200.json) had 2 threads, 16 fds
and zero children on every recorded cleanup. [Ruff and mypy](static.txt),
[Cargo fmt, locked Clippy and 22 tests](rust.txt) passed. Hosted CI, macOS,
a native matrix and a full renewed memory gate were not run.
