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
