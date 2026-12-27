# M4 measurement registration

This M4 registration is for the isolated experimental QuickJS spike. The M2 gate passed 11/11 in commit `18c792a`; M3 passed six owned cases in `723d447`; its retained independent replay is `cc0e61e`. Earlier M4 pilot outputs that lacked a valid warm audit are excluded from the acceptance run and retained outside the repository.

## Fixed workload

Use the 17 registered M2 and M3 fixture cases in `experiments/engine_spike/m4_measure.py::TARGETS`, in fixture-file order, for three complete rounds. One fresh Linux process serves each cold cell. No fixture, scorer, input or policy changes are permitted during the run.

For each cell, cold latency starts immediately before process launch and ends when the parent receives the first complete cold result record, including process startup, QuickJS initialization, navigation, extraction, tokenization and IPC. The child then performs 20 serial warm navigations in that process and records each duration and full scorer result. Warm rows remain present in order.

The parent samples the child and all recursive descendants from `/proc/*/smaps_rollup` every 10 ms while the process is active and after the cold receipt through the final warm response. Save every complete sample and the largest complete PSS sum, process count at peak, maximum observed process count, process birth identities and incomplete sampling count. A missing or malformed sample invalidates the per-cell PSS result. Sampling may miss transient peaks.

Every cold and warm response retains the existing compatibility scorer output, Markdown token count, canonical JSON token count and hidden-marker checks. Unsupported APIs or failures are never successful empties. All navigation and scripts use the existing `SafeTransport` with loopback allowlisting only for owned fixtures. Positive owned navigation and a redirected request to disallowed `127.0.0.2` are registered SSRF checks.

## Acceptance and analysis

- All 17 cold fixture results must pass the existing scorer, including all required strings, actions, table cells, action states where registered, routing transitions, and 100 percent hidden exclusion. Warm results are audited with the same scorer and token checks.
- Each cold workload must use one engine process and have sampled peak PSS below 100 MiB.
- Cold latency must be below 300 ms for every applicable case. Record the 51 observations and report each fixture’s rounds, median and range.
- Report all 20 warm observations and their median for every round and case.
- Run 200 open/close cycles in one process after runtime initialization. Save a baseline before cycle 1 and each of the 200 post-close readings for thread, process and file-descriptor counts. The three series must remain flat.
- Use the established descriptive rule from `evidence/head-to-head/CRITERIA.md` and its December 16 cold amendment. Overlapping three-round ranges or a median gap no larger than the larger within-series range are reported as within observed spread. This is not a statistical-significance claim.
- Preserve failed observations and timeouts. No retries replace final-run failures. Final analysis stops if a registered gate fails.

## Evidence and environment

Use Linux filesystem storage and the existing Python environment. Record the exact source revision and digest, fixture/scorer hashes, Python/Node/QuickJS versions, kernel, CPU count and load. Keep the full row stream, every process sample, warm metrics, scorer JSON, tokenizer metrics, SSRF receipts, lifecycle samples and the replay verifier. Report any command that fails before or during a workload separately.
