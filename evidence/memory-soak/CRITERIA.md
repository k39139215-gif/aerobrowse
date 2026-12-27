# Frozen-tree memory gate (12 December 2026)

This protocol is registered before the control or workload runs. It does not
reinterpret or replace the failed `soak-verified-20261212` receipt. Product files
are unchanged in this slice unless an independently reproduced leak requires a
test-first fix and a new freeze/run pair.

## Freeze and inputs

Commit all pending source, tests, documentation and historical evidence. Require
empty `git status --porcelain` before the pair. Record HEAD, the existing source
hash, and SHA-256 hashes of every tracked working-tree file in an external freeze
manifest. Verify every file before/after each run. Write all run output outside
the checkout so the frozen tree stays clean. Commit receipts only after both runs.
Any source mismatch, interrupted/shortened run, missing sample/diagnostic interval,
request error, cleanup failure or malformed evidence prevents gate closure.

## Runs and diagnostics

Run sequentially on the same host and Python environment: control first, workload
second. Each runs five warmup minutes plus 30 measured minutes (2100 seconds).
The control initializes the same imports, fixture server and session manager but
creates no browser sessions or requests. It emits equivalent idle/cleanup records
every four seconds. Workload repeats create, navigate, fill, click, verify and
close, using the existing isolated owned fixture and unchanged kernel limits.

Both use the same monitor: parent RSS/thread/process/fd every ten seconds, plus
equivalent post-cleanup counts. At elapsed 0, 300, 600, ..., 2100 seconds, capture
tracemalloc snapshots (one traceback frame), traced/current/peak/overhead bytes,
GC counts/thresholds/generation statistics and scheduling delay. Snapshots are
dumped then released; no forced GC, allocator trimming or retained snapshot list.
Periodic diagnostics can land during a live cycle; only cleanup rows enter the
gate. Diagnostics characterize the parent; child Python allocation tracing and
native allocations are not covered. All browser descendants must disappear at
every close, so child lifetime is independently bounded by the cleanup checks.

## Registered pass/fail rules

Use the 30 complete measured minute bins after warmup. Every bin must have cleanup
samples. Let B be the median cleanup RSS in the first measured minute. Evaluate
minute minima to suppress transient snapshot/serialization allocations.

1. Magnitude: FAIL if any measured minute minimum exceeds B by more than **2%**.
   This is a declared engineering tolerance, not a measured improvement or a
   statistical confidence interval. Report exact bytes and percent even below it.
2. Trend: on the final 15 minute minima, calculate the median pairwise slope
   (Theil-Sen, bytes/minute) and signed pairwise concordance (ties count as zero).
   FAIL if concordance is at least **0.6** AND the positive slope projected over
   30 minutes exceeds **1% of B**. A rising series can fail below the 2% cap.
   Report both statistics even if the magnitude test passes.
3. Cleanup threads and fds must equal their first post-warmup values on **every**
   subsequent cleanup sample; child process count and active sessions must be zero.
   Periodic active-load counts are diagnostic and are not compared with idle counts.
4. Require at least 180 periodic samples, all eight scheduled allocation/GC
   snapshots, >=1800 measured seconds, and matching freeze hashes at both ends.
   Sampling/diagnostic lateness greater than 30 seconds invalidates a full run.
5. Both control and workload must pass individually. Control drift is explanatory
   evidence, never subtracted to turn a failed workload into a pass. Compare
   allocation diffs and GC statistics before concluding whether growth is a leak.

The previous six-increase detector is also reported as a historical diagnostic;
it does not silently become a pass for its original receipt. Passing this protocol
closes only the declared 30-minute Python parent/lifecycle gate. It is not proof
of indefinite boundedness, production readiness, native Rust soak parity or
Windows/macOS browser isolation.

## Harness contract

Inputs: mode control/workload, frozen manifest, exclusive output directory,
positive duration/warmup (short duration explicitly labelled). Outputs: JSONL
samples, binary allocation snapshots, summary and immutable-source verification.
Errors leave a failed summary and nonzero exit; overwrite is refused. Analysis is
offline after each run, so full history and snapshot comparisons cannot grow the
measured process. Unit tests cover threshold boundaries, rising/flat/oscillating
series, resource drift, missing intervals and changed frozen source.
