# Snapshot observer diagnostic

Registered before this supplemental diagnostic. This is not an acceptance run,
does not replace either full-duration run and cannot change their criteria.

Using the unchanged frozen product and the same Python/Linux environment, create
the fixture and session manager, start one-frame allocation tracing, capture the
initial diagnostic, then complete five ordinary create/navigate/fill/click/close
cycles. Stop browser work. Record parent resources and live traced bytes directly
before and after eight consecutive calls to the same snapshot/GC diagnostic.
Do not force GC or trim the allocator. Temporary binary snapshot files are
discarded after their sizes and hashes have been recorded; JSON rows are retained.

This isolates snapshot execution from concurrent browser work. It can demonstrate
an observer effect for this sample, but cannot allocate every byte of either full
run's RSS growth to a specific cause or prove indefinite boundedness.

The first exploratory probe used ordinal labels in the shared diagnostic's
scheduled/elapsed fields. Its rows and source are preserved as
`snapshot-probe.jsonl` and `snapshot_probe_ordinal.py`; those fields are not
wall-clock measurements. The subsequent `snapshot-probe-timed.jsonl` schedules
each idle capture at the next whole second and records actual monotonic time.
Neither short probe is duration-gate evidence.
