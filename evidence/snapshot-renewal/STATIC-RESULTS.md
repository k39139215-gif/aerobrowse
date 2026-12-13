# Static completeness measurement • 13 December 2026

The [amendment](STATIC-CRITERIA.md) and held-out documents were committed in
`ac48da9` before implementation. Python and Rust changed in `3d4eb6d`. The
measurement used a clean checkout of `6dc81d8805ddc2ddb5b56c1fe854a3c885b6f8c5`
verified by Windows Git. WSL Git could not resolve the Windows worktree pointer.
[Summary and oracle hashes](static/summary.json) and [raw snapshots](static/results.jsonl)
record the measured inputs and outputs. The 18-case oracle hash matches the
previous compatibility run. Use the existing Linux Python environment and built
frameworks to run `python -m benchmarks.compatibility.static <new-output-dir>`.

| Group | Successful fetches | Flagged misses | Unflagged misses | Flagged complete | Unflagged complete | Correct escalation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 18/18 | 12 | 1 | 1 | 4 | 18/18 |
| Held out | 3/3 | 0 | 0 | 3 | 0 | 3/3 |

The original matrix had 30/76 strings, 14/48 actions and 94/94 prohibited
strings excluded. All ten client shells were flagged. Angular also raised
custom_element. Same-frame SSR and shadow SSR raised iframe and declarative_shadow
respectively. Cross-frame SSR supplied the expected notice and raised iframe.
Lazy SSR missed one string and raised no flag. The original observation that
script-only delayed insertion has no reliable static signature still applies.
Only the two JavaScript reasons can change escalation.

| Held out | Required strings | Reasons | Escalated |
| --- | ---: | --- | --- |
| article-ad | 3/3 | iframe | no |
| light-ui | 2/2 | custom_element | no |
| long-report | 5/5 | custom_element | no |

The held-out group had 1/1 actions and 3/3 prohibited strings excluded. These
examples deliberately contain structural markers, so their flag rate cannot
estimate a typical site's false-positive rate. Completeness here refers only
to required strings. The fixture measurement used Python Turbo. Rust parity is
measured with the same 38 pruner vectors, without a separate native HTTP matrix.

Before the change, all 38 Python vectors and 18 static matrix checks failed,
and the Rust aggregate reported a missing field on every vector. Python also
counted a doctype at the 29-word boundary and both cores escalated on a hidden
input mount. The second hidden_mount test was renamed hidden_input_mount after
the initial run to avoid duplicate IDs. The final focused run passed 56/56 and
the Rust corpus passed. The metrics test includes a failed-fetch control.
See the before/after files alongside this report.

## Product literal scan

Run `rg -n -F -f evidence/snapshot-renewal/needles.txt aerobrowse rust_core/src`
from the repository root. The [114 patterns](needles.txt) cover nonnumeric oracle
strings, action labels, non-root destinations, feature IDs, distinctive markup,
route and held-out text. The [33 matching lines](literal-matches.txt) contain
Name in API identifiers, Account in Accounting, Nested in a Windows job comment
and count: 0 in redirect_count. Zero fixture-specific literals were found in
those matches. The generic app-root mount convention predates this slice.
The original Rust pruner unit tests, including overlapping fixture strings,
now live in tests/rust_pruner.rs. This scan is bounded by the published list.
