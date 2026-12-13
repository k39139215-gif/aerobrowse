# First navigation response · 13 December 2026

The black-box run is closed at f2274a1. Keep its data, fixture code and oracles
unchanged. This follow-up targets missing content in the first Fidelity response
and redundant work calculating token metrics. No changes to static escalation,
network policy, isolation, visibility or scoring.

## Navigation

After DOMContentLoaded, allow up to 400 ms for visible same-origin HTTP frames
still loading, scripted empty semantic content regions, and explicit busy regions.
Bound pending targets and use a single deadline across all of them. Resolve early
when the observed targets populate, finish loading or disappear. Unrelated DOM
churn must never extend the deadline. Skip the grace period on ordinary pages,
explicit Python commit/load/networkidle waits and subsequent snapshots. Keep
Python within the remaining navigation wait budget. On grace expiry, capture the
current DOM once more. Real browser, policy and action errors still propagate.
Only the final generation and its exact nodes may be used for actions. No page
identifiers, oracle data or script inspection to decide readiness. This heuristic
cannot predict arbitrary future insertions. Keep visible same-origin advertising
content subject to the normal frame policy and score the original exclusion.

## Token accounting

For each successful direct engine fetch, count the complete serialized result
once after adding the session envelope. Preserve exact stand-alone pruner and
Fidelity metrics and outer worker deferral. Reuse successful tokenizer version
metadata in-process. Initialization and measurement failures remain explicit.

## Verification

Reproduce delayed content and delayed frame failures before editing the product.
Check Python and native Chromium, hidden content, disabled and stale actions,
explicit waits, never-ready pages, a supervised client and serialized counts.
Use the original 21 oracles with the same Linux run_cell worker and scoring,
no tracing. Compare all three existing browser rounds against three new rounds
of one cold plus 20 warm requests on each page. Include raw scores, held-out
misses, timing ranges, peak tree PSS and process counts. Report any regression.
The runs are separated in time, so avoid causal speed or memory claims.

For token work also count real encodes and version lookups on an owned page
with many actions. Measure 11 warm fetches after warmup per process in three
alternating baseline/candidate pairs, same machine and interpreter. Apply the
head-to-head range rule. Preserve errors and compare stable outputs. A shortened
lifecycle check cannot renew the previous 30-minute memory result.
