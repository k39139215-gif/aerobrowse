# Linux cold-only amendment registered December 16, 2026

Phase 3 passed its full Linux gate and the 21 static / 18 browser equivalence
checks. This amendment reruns the cold rows of the original comparison on
Linux storage using the Phase 3 product. The original results and scorer stay
unchanged.

Use all 21 pages, three rounds and all four original configurations. Rotate
S, B, D and J by fixture index plus round index exactly as specified in
[CRITERIA.md](../CRITERIA.md). Keep the same fixture builds, byte-identical
registered oracles, owned origins, policies, cgroup wrapper, 256-task quota,
launch barrier, 60-second deadline, extraction calls and scoring adapter.
Each cell has one cold navigation and zero warm calls. A fresh process serves
each cell. No ready-selector wait, pre-call idle window or synthetic warmup
is added. Record returned work and every failure.

The source export, fixture builds, node_modules, Python environment and Obscura
binary reside on Linux storage. Existing dependencies are copied without an
install or upgrade. The fixture JSON files retain their registered raw bytes,
including line endings. Verify the two original Obscura SHA-256 values and the
fixture hashes before and after the run. Use Obscura solely as a black box.

The new --cold-only runner option changes only the number of dispatched
requests. Its failing-first real-worker test proves one HTTP request for the
cold option and 21 for the unchanged default, with successful responses and
cleanup. Existing scoring, spread and observer tests run alongside it.

Publish all 252 attempted cells, raw responses and a dated amendment beside the
original report. Apply its three-round range rule per fixture. Report medians,
ranges, each loss and quality differences. The original mounted-filesystem
run and the new run occurred at different times. Their medians alone cannot
attribute a change to the Phase 3 implementation. Cold-only memory observations
cover a shorter lifetime than the original cold-plus-warm PSS observations.
