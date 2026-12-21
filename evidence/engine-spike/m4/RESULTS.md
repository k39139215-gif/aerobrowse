# M4 measurement result

## Run

The registered M4 matrix ran on the Linux filesystem from the Phase 5 source
checkout. It completed all 51 cells across 17 fixtures and three rounds. The
raw row stream, process samples, warm pages and summaries are retained at
`/home/kartik/aerobrowse-linux/m4-matrix-current-20261221/`.

The source gate stopped with `compliant_rows = 0`. The run is preserved as a
failed registered gate. Criteria were not relaxed.

## Measured values

| Check | Result |
| --- | ---: |
| Registered cells | 51 / 51 completed |
| Compliant cells | 0 / 51 |
| Cold latency median | 493.143519 ms |
| Cold latency range | 422.398341–2102.917215 ms |
| Cold latency below 300 ms | 0 / 51 |
| PSS below 100 MiB | 48 / 51 |
| One process at peak | 51 / 51 |
| Warm observations | 1,020 / 1,020 |
| Required strings found | 213 / 213 |
| Hidden strings leaked | 0 |
| Expected actions matched | 126 / 126 |
| Incomplete process samples | 34 / 51 |

The three rows above the PSS threshold were the registered Angular framework
rows. The latency gate failed for every row. Incomplete sampling was retained
as recorded by the harness and was not converted into a pass.

## Security and lifecycle evidence

The repaired SSRF receipt is retained at
`/home/kartik/aerobrowse-linux/m4-ssrf-current-20261221/ssrf.json`. It passed
the positive loopback navigation and blocked both script and navigation
redirects to `127.0.0.2` with `BLOCKED_DESTINATION`.

The lifecycle receipt is retained at
`/home/kartik/aerobrowse-linux/m4-cycles-current-20261221-run2/cycles.json`.
It passed 200 open/close cycles plus the baseline. Every reading stayed at
three threads, one process and seven file descriptors.

## Decision

M4 is STOPPED at the registered gate. The source still provides strong
functional and hidden-content results, but it does not meet the registered
cold-start or PSS criteria in this run. No performance claim against Obscura
is made from this matrix.
