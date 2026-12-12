# Compatibility measurement contract

Registered before fixture execution. Preserve the four existing built framework
fixtures and add SSR/CSR pairs for same-origin iframe, cross-origin iframe, open
shadow DOM, forms, spanning/nested tables, delayed hydration and client routing.
Ground truth is `tests/compatibility/ground_truth.json`, written before runs.
It describes rendered content, exact label/href actions, prohibited strings,
table cells/relations, readiness and route transitions. No third-party code or
dependency changes are needed. Existing pinned framework builds are reused.

Run Python Turbo (static) and Fidelity (isolated Chromium) for every case. Static
CSR output is expected to miss rendered content; measure those losses against
the same rendered oracle, while separately asserting its escalation flag is true.
SSR flags must be false. Static inability to load embedded/shadow content remains
visible in raw scores, not silently removed from denominators. Existing framework
fixtures retain their original delivery modes (React/Vue/Angular CSR; Next SSR).

Metrics per fixture/engine: expected-string recall; prohibited-string exclusion
rate (the requested must-not-appear precision, not conventional classification
precision); exact action multiset matches, missing/extra actions and precision;
table-cell fidelity at explicit table/row/cell locations, including spans,
headers and nested-table links. Zero denominator is null, not 100%. Prohibited
strings are searched in content/actions/tables/title, excluding diagnostic sizes
and the original source. Browser forms and routes receive actual action checks.
Wait only for fixture readiness (10 seconds), never until extraction matches the
oracle. Failures and before/after results use separate exclusive files.

PSS: a bounded monitor samples `/proc/<pid>/smaps_rollup` for the Python parent
and its recursive browser descendants every 100 ms plus stage boundaries. Read
the exact `Pss:` field in KiB and convert to bytes. Keep the largest complete sum
per fixture and stage, its PID identities/counts, timing, sample count and errors.
Start framework servers outside the measured parent so Node is not misclassified
as Chromium memory. The sampler must not keep all samples or force GC. Missing,
denied or malformed reads are explicit; never replace PSS with RSS or call an
incomplete sum a peak. Also record RSS at the same point for comparison.

Summed PSS apportions shared pages across all mappings, avoiding summed-RSS
double counting. It is proportional resident physical memory, not exact unique
RAM exclusively owned by this tree (sharing with external processes, sequential
reads, kernel rounding and missed sub-100ms peaks remain limitations). A no-load
parent sample and post-close counts contextualize each fixture. No memory or
speed improvement claim follows from these single-fixture observations.

Potential product fixes require observed failing regressions first. Snapshot
traversal must exclude hidden/inert/non-content subtrees, preserve bounded output,
and include only accessible same-origin frames and open shadow roots. Cross-origin
frames expose a notice, never text/actions. Actions stay tied to exact nodes,
documents and mutation generations; frame navigation or shadow mutation invalidates
them. Preserve quotas, isolation, SSRF/DNS pinning and production tokenizer errors.
Any shared action-runtime change must remain byte-identical in Python and Rust.

Fixture correction before the final run: the first SSR lazy fixture pre-rendered
the late content, then replaced it at hydration. A failing test established that
this did not test delayed insertion. The final version keeps its server-rendered
catalog and context, but inserts the late content only after 250 ms. Ground truth
is unchanged. Preserve the original baseline and identify this one fixture as a
changed workload when comparing before/after numbers. Final PSS monitoring also
adds explicit stage-boundary samples to the original periodic sampling; no memory
improvement comparison is claimed between these different sampling profiles.
