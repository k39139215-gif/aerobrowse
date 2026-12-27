# Native repair head-to-head · December 19, 2026

The repaired build was compared against the pre-repair native build and the pinned Obscura v0.2.9 default and networkidle0 configurations. This is a cold-only amendment to the existing comparison. The original benchmark files and failed native-matrix observations remain unchanged.

## Run verification

- 21 pages, three rounds, four configurations, 252 cold requests and zero warm requests.
- All 252 responses replayed through the unchanged scorer.
- 126 native responses passed exact independent cl100k token recounting.
- All 252 cells had complete valid PSS peaks. Maximum observed process counts were 21 for each native session and one for each Obscura MCP server.
- 2,898 observed process identities were checked. No survivors or remaining wrapper cgroups were found.
- Obscura executable, worker, Chromium 1255, registered ground-truth files and framework build hashes matched their pins before and after collection.

## Cold latency

Each median covers 63 pages. Ranges cover all observations.

| Configuration | Median ms | Minimum–maximum ms | Median peak PSS MiB | PSS minimum–maximum MiB | Scored cells |
| --- | ---: | ---: | ---: | ---: | ---: |
| AeroBrowse native before repair | 3,148.261 | 2,073.175–4,658.974 | 484.980 | 479.997–631.032 | 63/63 |
| Obscura default | 50.108 | 29.402–604.192 | 37.075 | 32.475–89.110 | 63/63 |
| Obscura networkidle0 | 550.082 | 530.907–1,141.078 | 36.334 | 31.817–89.628 | 63/63 |
| AeroBrowse native after repair | 3,036.942 | 2,074.720–4,483.621 | 483.862 | 479.150–650.964 | 63/63 |

Per-page comparisons use the original three-round spread rule. N is the pre-repair native build and A is the repaired build.

| Pair | Losses | Within spread | Wins |
| --- | ---: | ---: | ---: |
| N vs Obscura default | 21 | 0 | 0 |
| N vs Obscura networkidle0 | 21 | 0 | 0 |
| A vs Obscura default | 21 | 0 | 0 |
| A vs Obscura networkidle0 | 21 | 0 | 0 |
| N vs A | 0 | 21 | 0 |

The native repair’s lower aggregate median differs by about 111.320 ms, inside the observed per-page ranges. None of the 21 page comparisons detects an improvement beyond spread. The latency increase for matching N/A cells is also within spread across all 21 fixtures.

The output-thread repair did not produce a cold latency difference outside the observed spread on any page. Its measured purpose was stable native lifecycle thread counts. Both native variants were slower and used more peak PSS than either Obscura configuration on all 21 pages under these cold-only fixture measurements.

## Content quality

| Configuration | Original required text | Original exclusions | Original correct/returned/expected actions | Original matching table cells | Held-out required text | Held-out exclusions |
| --- | --- | --- | --- | --- | --- | --- |
| AeroBrowse native before repair | 228/228 | 282/282 | 144/144/144 | 0/72 | 30/30 | 6/9 |
| Obscura default | 204/228 | 144/282 | 114/120/144 | 0/72 | 30/30 | 6/9 |
| Obscura networkidle0 | 210/228 | 144/282 | 120/126/144 | 0/72 | 30/30 | 6/9 |
| AeroBrowse native after repair | 228/228 | 282/282 | 144/144/144 | 72/72 | 30/30 | 6/9 |

The repaired native build retains all structured table-cell matches across the original fixtures. The pre-repair native binary has no structured table-cell API in its returned results. Both native variants meet the listed text, exclusion and action checks. Both Obscura variants return prohibited hidden content and miss structured table metadata under this unchanged scorer. Their latency advantage comes with these measured content-quality differences.

## Artifacts and caveats

The raw run, source receipt, input hashes, driver log and independent analysis are under `comparison-run/`. All 63 samples per arm produced complete PSS peaks. Incomplete 100 ms process-tree sample counts were 289 for N and 301 for A. These are retained as sampling metadata, and the valid complete-peak rule passed every cell. The raw JSONL SHA-256 is `647dd07f9101cc0bec70a9f75e2328e04c2d2f4ed644524e361712caba8d151a`.

A separate earlier 252-cell attempt is retained under `invalid-fixture-run/`. It served directory listings because the isolated copy omitted framework index pages and much of the Next.js build output. Its timing data is excluded. The final run restored the exact previously hashed fixture builds.

The WSL receipts are dated December 19, 2026. The provided client-date context says December 14, 2026. That timestamp discrepancy remains unresolved. This amendment reports recorded timestamps without inferring a client-local date. Results are scoped to the owned fixtures and registered harness and do not establish general web performance or statistical significance.
