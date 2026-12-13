# Snapshot runtime memory renewal • 13 December 2026

Use the [untraced protocol](../memory-production/CRITERIA.md) unchanged for
thresholds and timing. Run one diagnostic control (300 seconds idle, no warmup)
then one workload (300 seconds warmup plus 1,800 measured seconds) sequentially
on one clean, committed, hashed tree. Keep all output external until verification.
Use delegated Linux cgroups, the existing 256-task setting, and the loopback
fixture only. No tracemalloc, snapshots of allocations, forced GC, allocator
trimming, concurrent benchmarks or concurrent browser tests.

Each workload cycle must create a session, navigate in Chromium, wait up to
10 seconds for the same-origin child, verify text and actions in the child and
in an open declarative shadow tree, fill Name, click Update, verify the update
and nested snapshot again, then close. Check hidden sentinels. Preserve busy RSS
sampling every 100 ms and at action boundaries. Collect a cleanup row per cycle,
including the final row at or beyond 2,100 seconds, and all 211 scheduled parent
samples at ten-second intervals with lateness no greater than 30 seconds.

A separate observer outside the workload tree samples the Python parent and
all recursive descendants approximately every 100 ms and at action boundaries.
Use the compatibility parser for the exact Pss field of each smaps_rollup. Keep
each cycle's largest complete sum with simultaneous-sample RSS, member identities,
phase, timestamp, and counts of incomplete reads. Keep RSS maxima separately.
Require a complete live observation per cycle. Exclude partial reads and report
races. Missing cycles, denied access, malformed readings, inconsistent totals,
changed frozen files, runtime errors or incomplete cleanup coverage invalidate
acceptance. PSS apportions shared pages. Sequential sampling can miss brief peaks.
There is no new PSS or tree RSS threshold.

Use the first measured minute's median cleanup parent RSS B. Fail if any of 30
minute minima exceeds B by more than 2%, or if the last 15 minima have signed
pairwise concordance >=0.6 and a Theil-Sen slope projected over 30 minutes
above 1% of B. Every post-warmup cleanup must have flat threads and fds, zero
descendants and zero active sessions. No control subtraction. Only the full
workload is eligible. Compare with both prior untraced runs, which lack PSS.
