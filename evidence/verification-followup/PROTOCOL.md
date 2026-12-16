# Verification and measurement follow-up · December 16, 2026

The user authorized the remaining verification and measurement gaps, and
selected finishing those gaps before starting Phase 5. This continuation
retains the existing product, flags, isolation, dependencies and historical
receipts. Stop on a failed acceptance gate and preserve its result.

## Registered checks

1. Run the five Windows-specific tests skipped by the Linux gate and the
   host-network refusal check with the existing Windows Python. Record its
   interpreter, packages, exact checkout path and individual results. These
   checks prove their bounded contracts and do not establish Windows browser
   support.
2. Run the existing opt-in Python/Rust MCP comparison on Linux with the release
   native binary and delegated quotas. Retain its six rounds, including the
   recorded warmup, and report errors and scope limits. It uses one owned form
   workflow and cannot establish general parity or a language-only speed claim.
3. Measure CPU-accounting overhead using Linux source exports before the fix
   at 8b61d1a and after the fix at c78c3f7. Alternate the sides across five
   rounds on one owned static form. Each new SDK process performs one cold
   navigation and 30 warm navigations. Time the public SDK calls and cold
   process launch separately. Verify the content, actions, real token counts,
   normalized output equivalence, actual server request counts and cleanup.
   Record all observations. Compare round medians and ranges using the
   existing descriptive spread rule. No estimate of token counts is allowed.
4. Measure the existing synchronous resource-check helper in a separate real
   cgroup microprobe, retaining the watchdog and accounting. Run a separate
   cProfile observation to identify CPU-check cost in the SDK path. Exclude
   profiling observations from latency summaries. A microprobe does not prove
   an end-to-end change. No safeguard is disabled for a timing control.
5. Capture new per-process PSS with command lines, executable, parent PID,
   creation time and namespaces on current direct-engine and supervised SDK
   paths. Use forms-ssr, same-frame-ssr and Angular, three rounds each. Each
   cell runs one cold and 20 warm navigations with the existing owned
   fixtures, scorer, wrapper and launch arguments. Include every process
   in the parent tree and verify role metadata against the same PID birth
   identity as the PSS reading. Preserve unknown roles if metadata is absent.
   Label the new measurements separately from the December 13 archive.
6. Audit a current parent allocation profile separately from PSS sampling.
   Tracemalloc covers Python allocations only. It cannot attribute native
   tokenizer, Node or Chromium memory. No memory reduction is implemented
   or claimed without a separate decision and validation.
7. Inspect available remote CI refs and runtime access read-only. A hosted
   result for another commit does not verify the local checkout. The prior
   no-push rule remains. Report any unavailable hosted or macOS validation
   with the concrete access gap.

Only one benchmark workload runs at a time. Record load and CPU count.
Use the prepared Linux venv and native binary without installing packages.
Commands expected to exceed three minutes run in the background with output
to a file and are polled. Each completed milestone gets results, progress
and a local commit. No push or merge. Phase 5 remains unstarted.
