# Native compatibility verification · December 17, 2026

**STOPPED / FAILED at the completed compatibility gate.** Both tables-ssr and
tables-csr failed in every round at the first-response and readiness-assisted
boundaries. These are twelve failed quality checks across six page/round cells.
The raw responses contain flattened table text and omit the structured `tables`
field. The unchanged scorer matched 0 of 72 expected structured table cells at
each response boundary across the original eighteen cases. The native memory
and lifecycle soak remains unstarted under the [registered stop rule](PROTOCOL.md).

All 21 pages ran in file order for three rounds, covering 63 cells, 404 public
operations and 177 successful retained snapshots. Independent replay verified
every scorer result and all 177 exact Markdown token counts. Its successful
verification exit confirms the recorded failed gate. The matrix itself exited 1.

| Original eighteen cases, over three rounds | First response | Readiness-assisted snapshot |
| --- | ---: | ---: |
| Scored observations | 54 | 54 |
| Required strings found | 228 / 228 | 228 / 228 |
| Correct action multiset | 144 / 144 | 144 / 144 |
| Hidden exclusions passed | 282 / 282 | 282 / 282 |
| Structured table cells matched | 0 / 72 | 0 / 72 |
| Declared action states matched | 24 / 24 | 24 / 24 |

React, Vue, Angular and Next.js passed at both boundaries in all three rounds.
This observation covers the existing Rust/Chromium product. The separately
stopped experimental engine remains at its earlier M2 result. Both declared
route transitions passed in every round, giving 6 / 6. Stale-action rejection
passed 45 / 45, blocked localhost destination errors passed 63 / 63, and explicit
close passed 63 / 63. These owned cases establish no complete API or network parity.

The three held-out documents supplied nine observations at each boundary. Their
required strings passed 30 / 30 and actions passed 3 / 3. Original exclusions
passed 6 / 9 because article-ad returned the same-origin sponsor text in all
three rounds. Those six boundary failures remain separately retained under the
existing [dated ad-frame amendment](../../ad-frames/RESULTS.md). They did not
cause this gate failure. No original oracle or earlier result was edited.

Execution used a Linux filesystem export at
`/var/tmp/aero-native-renewal-20261217/source`, frozen at preparation commit
`2cf0d033bd47c3ea5352e93106f1e0ffbbe4e44f`. All 1,515 frozen files matched at
both execution boundaries and in independent replay. Source fingerprint
`ecf1a3abd1f1482346d2f5e841431eba1a666fa1d34d78219d5dfdc22dde85eb`
is retained in the [freeze manifest](observation/freeze.json).

The locked offline release build succeeded and all 22 Rust tests passed. The
observed cargo and rustc versions were both 1.100.1. The source-matched executable
was `/home/kartik/aerobrowse-linux/target/release/aerobrowse`, with SHA-256
`92f77bc5e777d81f734d05ca6f0784cb67a9555f1401f6a8e899279a070898f9`.
The [build output](observation/build.txt), [exit](observation/build.exit) and
[binary receipt](observation/binary.sha256) are retained.

The initial launch stopped before any page because the new export lacked the
built React, Vue and Angular fixture bundles. Its [exception log](observation/matrix-driver.txt)
and [exit 1](observation/matrix.exit) remain preserved. Existing unchanged bundles
were copied from the previous Linux export, then collection restarted into a new
`matrix-recovered` directory. All six original fixture input hashes matched,
including the bundles and Next.js build identifier. The four built inputs also
matched at the collection boundaries. No failed product observation was replaced.

Each cell used the existing delegated wrapper and reported exit 0, no surviving
observed process identities and no remaining wrapper cgroup. The receipts retain
observed identity counts and survivor results, but omit the full PID/birth-time
lists. That omission limits independent reconstruction of the cleanup checks.
No snapshot included a canonical `serialized_output` field, so exact canonical
JSON metrics remain absent. No estimate, native memory result or latency
comparison is inferred from this run.

Preparation in `2cf0d03` included three failing-first tests. The final combined
allocation/native invocation passed seven tests, including four native tests.
They reject missing tables, incorrect states, incomplete or unordered coverage,
and disagreement with retained raw responses. Only the recorded sponsor
exclusion is historical, and missing article content still fails. Touched-file
Ruff and formatting and focused mypy passed. Finalization reran those checks
and independently replayed the archived matrix. The seven tests passed in 0.70
seconds. Mypy used its configured annotation coverage and did not check
unannotated function bodies. No product or dependency changed.

The [raw operations](observation/matrix-recovered/raw.jsonl),
[matrix summary](observation/matrix-recovered/summary.json),
[collection log](observation/matrix-recovered-driver.txt),
[independent verification](observation/verification.json), and
[archived-copy replay](observation/archive-replay.json) preserve this result.
Replay checks all 65 matrix data-file hashes, the binary, frozen source and six
original fixture inputs. Full source/binary replay also needs those retained
external files at their recorded paths. With the Linux environment active, run
`python evidence/verification-renewal-2026-12-17/native/verify.py FROZEN_SOURCE ARCHIVED_MATRIX FRESH_REPORT_JSON`.
The verifier creates a new report and does not rewrite the collected matrix.
Finalization retains its [fresh replay](finalization/replay.json),
[focused check output](finalization/checks.json) and
[archive hash comparison](finalization/receipt-checks.json). The comparison
verified eleven allocation, fourteen Python memory and 65 native data-file hashes.
