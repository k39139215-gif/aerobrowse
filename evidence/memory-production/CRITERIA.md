# Memory replication without allocation tracing

Registered before acceptance runs. Preserve every earlier receipt. Freeze a clean
committed tree and record its commit, source SHA-256 and every tracked file hash.
All run output stays outside the checkout until final freeze verification.
Product code is unchanged unless an independently reproduced leak requires a
failing-first fix and a new frozen replication pair.

Run a short five-minute no-workload control, then two independent processes each
performing five warmup minutes plus 30 measured minutes of the existing owned
fixture create/navigate/fill/click/verify/close workload. Use the same Linux/WSL
Python environment and delegated kernel quotas as the previous experiment.
Do not enable tracemalloc, allocation snapshots, forced GC or allocator trimming.
No concurrent benchmarks or browser tests during these three runs.

Reuse the previous decision function unchanged: B is median cleanup parent RSS
in the first measured minute; use 30 measured minute minima. Fail if any minimum
exceeds B by more than 2%. On the final 15 minima, fail if signed pairwise
concordance is >=0.6 AND Theil-Sen slope projected over 30 minutes exceeds 1% of B.
Every post-warmup cleanup must have exactly its baseline threads/fds, zero
descendants and zero active sessions. Both full runs must pass independently.
No control subtraction or threshold adjustment. The short control is diagnostic,
explicitly ineligible to close a 30-minute gate.

Record parent RSS, threads, fds, descendants and active sessions every ten seconds
and after each cycle. Sample summed parent-and-descendant RSS every 100 ms while
a cycle is active and at navigation/fill/click completion. Retain the maximum
sample and its phase/time/counts per cycle, plus number of samples and incomplete
reads. This is the busiest **sampled** point, not an exact instantaneous peak.
Summed RSS includes shared pages more than once; it is not unique physical RAM.
Process disappearance during a read is recorded; inaccessible RSS or no complete
live-browser sample invalidates that cycle's memory coverage. Report the number
of racing samples even if a later complete sample covers the cycle.

Require all 211 scheduled ten-second samples, no duplicates, lateness <=30 s,
one busy-tree result per completed cycle, >=1800 measured seconds, no runtime or
cleanup errors and unchanged frozen files. Check the final cleanup beyond the
measurement boundary too. Record tree-RSS distribution and early/late medians;
the inherited parent-memory thresholds are not silently applied to a different
metric. Child memory has measured coverage and fixed product quotas, not a newly
invented numeric pass threshold.

Compare both runs and the short control with the prior tracemalloc-on result,
including absolute RSS/growth differences and all failures. No performance or
memory-improvement claim: instrumentation differs and product code is unchanged.
Passing closes only this fixture's 30-minute Python-parent/worker-lifecycle
replication gate. Native Rust soak, indefinite/long-lived sessions, hosted CI,
macOS, production readiness and the separately requested compatibility slice
remain outside these measurements.

Harness contract: optional allocation tracing defaults to the historical mode;
production mode refuses pre-enabled tracing, streams bounded observations, and
does offline analysis only after each process exits. Missing/partial evidence,
an error, changed source or shortened duration never yields gate eligibility.
