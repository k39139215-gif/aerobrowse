# Native output thread repair

## Repair

`native-session` no longer sends responses through `tokio::io::stdout()`. That
adapter schedules writes on Tokio's mandatory blocking pool, which the diagnostic
showed creating a late `tokio-rt-worker`. The session now creates one dedicated
`aero-native-output` thread before its first request. Responses are sent through
a bounded channel and acknowledged after the dedicated writer flushes each frame.
The writer exits and is joined when the session ends. Network policy, isolation,
tokenization, hidden filtering and response framing were unchanged.

## Failing-first and gates

The new source regression failed before the repair because `run_session` still
contained `tokio::io::stdout()` and had no dedicated output thread. After the
repair it passed with the existing diagnostic tests. The Rust gate passed 27
tests with one explicit ignored profiling test. Clippy and format checks
completed without findings.

## Smoke observation

The repaired binary was built from the current source on Linux storage. A
150-second diagnostic smoke run completed 49 lifecycle cycles, 148 exact token
checks and 49 complete PSS peaks. The thread identity analysis reported one
post-warmup count, 15, with no identity transitions. The dedicated writer was
present from the first sample and appeared as `aero-native-out` because Linux
limits thread comm names to 15 characters. File descriptors stayed at 9 and
post-close processes and active sessions stayed at zero.

The smoke run was deliberately shortened and does not close the registered
300-second warmup plus 1,800-second measurement gate. Its generic shortened
assessment reports missing full-duration bins. That result is retained as a
stability check only.

## Binary

The repaired binary SHA-256 is
`7d000b27855b8f43267bff1e62dc3b291ca34c76b307fb5df6756b4087d85c30`.

## Registered soak after repair

The same native memory and lifecycle protocol then passed at full duration. The
five-minute warmup and thirty-minute measurement completed 600 cycles. The
independent replay verified all 1,801 successful snapshots against the real
tokenizer and checked the registered process-tree, lifecycle, source and binary
receipts.

| Check | Result |
| --- | --- |
| Warmup and measurement | 300 seconds and 1,800 seconds |
| Lifecycle cycles | 600 |
| Exact token checks | 1,801 passed |
| Complete PSS peaks | 600 of 600 |
| Scheduled samples | 211 of 211, maximum lateness 0.00523 seconds |
| Native parent cleanup threads | 16 throughout |
| Native parent cleanup file descriptors | 9 throughout |
| Child processes and active sessions after close | 0 throughout |
| Maximum minute-minimum RSS growth | 0.4939% |
| Projected thirty-minute RSS growth | 0.2822% |
| Surviving observed process identities | 0 of 12,622 |
| Remaining wrapper cgroup | No |
| Gate | Passed |

The source manifest covered 12 relevant files and matched at both boundaries
with digest `8ff160852961f180084acc676b9ee477efdc6b4bbfe4f98b040ded5399fc7284`.
The binary hash matched at `7d000b27855b8f43267bff1e62dc3b291ca34c76b307fb5df6756b4087d85c30`.
The raw run and independent verification are retained in
`soak-registered-passing/`. The earlier failed 613-cycle observation remains
unchanged under `../soak-registered/`.

The WSL receipts are dated December 19, 2026, while the client date context is
December 14, 2026. This chronology discrepancy is retained and unresolved. The
measurement is reported with its recorded timestamps and is not represented as
having occurred on the client-local date.
