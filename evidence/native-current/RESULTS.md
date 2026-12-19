# Current-source startup and native matrix results

## Changes and verification

The static Python path now defers security, tokenizer, and Turbo imports until
their first use. Default browser construction also leaves those modules unloaded.
Fetch starts exact tokenizer initialization on its daemon worker before the
network request. The Rust path shares one `OnceLock` tokenizer and starts its
initializer before native navigation. Initialization failure remains
`TOKENIZER_ERROR` on real extraction. No fallback estimate or pickle-loaded cache
was added. No dependency changed.

The head-to-head runner now accepts paired native-session binaries and feeds
their direct snapshots through the same scorer. Its new focused tests cover
native scoring and correlated request IDs.

The focused Python run passed 15 tests in 10.01 seconds. The retained Linux full
gate passed 721 Python tests with 7 skips in 1,118.14 seconds, 27 Rust tests
with 1 ignored profiling test, Ruff, formatting across 155 files, product mypy
across 24 sources, benchmark mypy across 12 sources, and strict Clippy.
The output files are in [startup/gates](startup/gates). Equivalence passed for
21 static cases and 18 browser cases, covering 78 raw responses. See
[the replay summary](startup/equivalence/summary.json).

## Startup timing

The latest paired run contains 24 cells across three alternating rounds, two
transports, and 0 ms and 50 ms response delays. Every pair returned identical
normalized output and exact token counts, and TLS verification succeeded. The
fixture measured 50 ms responses between 50.381 and 50.683 ms across 12 calls.

| Linux loopback condition | Before median, range ms | After median, range ms | Result |
| --- | ---: | ---: | --- |
| HTTP, 0 ms | 414.944, 389.690–587.783 | 416.949, 409.572–659.103 | Within spread |
| HTTP, 50 ms | 457.347, 412.664–472.188 | 426.670, 394.170–530.206 | Within spread |
| HTTPS, 0 ms | 439.887, 416.668–500.432 | 466.250, 409.204–475.145 | Within spread |
| HTTPS, 50 ms | 434.376, 406.867–476.231 | 445.767, 407.015–497.342 | Within spread |

The prior paired run is retained beside it. Both runs classify all four
conditions within spread, so these measurements support no latency improvement
claim. Full raw rows, summaries, and source receipts are in
[measurement-1](startup/measurement-1) and [measurement-2](startup/measurement-2).

## Native compatibility rerun

The first complete current-source run retained 63 cells and 174 token checks.
It recorded an operation timeout on `shadow-ssr`, round 1, which caused the
operation, first-response, and ready-snapshot checks to fail. That run remains
under [failed-first-run](matrix/failed-first-run). A focused rerun of
`shadow-ssr` passed in 7.32 seconds.

The full rerun passed all 63 cells across 21 fixtures and three rounds. It
passed all 177 exact token checks with zero unexpected matrix failures. The six
`article-ad` exclusion failures remain recorded under the existing visible
same-origin content policy. Independent replay verified 405 public operations,
all 63 cleanup receipts, 1,386 process identities, and zero surviving
identities. The binary SHA-256 was
`41ba85e1babd146a4dedb81802912cf913cc2ec7ed9b1290e073db140e07e6f8`. See the
[passing rerun](matrix/passing-rerun) and
[independent replay](matrix/verification-independent.json).

The matrix source contained 219 frozen files with digest
`541f6954d02098de51c1b19d60f77fb30c38fffe6db4d3822274dfc27dae0338`. Its
receipt identifies the source as `2833454-working-tree`, so the raw run records
the baseline commit plus the measured working-tree source. This evidence is
being committed with that source change.

## Next gate

The registered native memory and lifecycle soak has not started from this
current-source matrix. After this checkpoint is committed, the next run uses a
fresh Linux export and the registered 300-second warmup followed by 1,800
measured seconds. The acceptance rules remain in
[SOAK-PROTOCOL.md](../native-recovery-2026-12-17/SOAK-PROTOCOL.md).

Earlier out-of-scope repository issues remain listed in
[KNOWN-ISSUES.md](../KNOWN-ISSUES.md).

## Timestamp note

The WSL receipts record run times on December 19, 2026 UTC. The client date
context for this continuation is December 14, 2026. That chronology conflict
cannot be resolved from the available receipts. The captured timestamps are
preserved as recorded, without assigning a new wall-clock date to the runs.
