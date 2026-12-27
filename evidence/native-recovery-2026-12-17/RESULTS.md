# Native table recovery · December 17, 2026

The candidate restores structured native table output without changing Markdown
or token counting. It preserves cell spans, explicit and inferred header
associations, nested-table ownership, captions and hidden-content exclusion.
The implementation uses AeroBrowse's existing Python semantic contract and
adds no dependency.

Three new Rust table tests failed against the unchanged source, then passed
with the implementation. Both SSR and CSR real-browser regressions failed
against the previous release binary, then passed against the recovery binary.
All 25 Rust tests passed, as did eight allocation/native harness tests. Focused
Ruff and formatting, twelve benchmark-source mypy checks including untyped
bodies, and strict all-target/all-feature Clippy passed.

A separate failing-first harness test reproduced the missing process-identity
receipt. Cleanup now retains every observed PID and birth time, so new runs
can independently check these identities instead of retaining counts alone.
The historical omissions remain unchanged in the original observations.

The complete 21-page, three-round matrix passed for candidate ff2ab46. Both
response boundaries matched all 72 structured table expectations, 228 required
strings and 282 exclusions across the original fixtures. All 177 exact Markdown
token checks passed. Independent replay rechecked 1,386 retained process
identities with zero survivors. The earlier failed matrix remains preserved.
No speed or sustained-memory result is claimed from this matrix.

The broader Ruff probe reproduced the six existing findings in integration
examples. Those are recorded in the retained log for the following quality
milestone. They are not represented as passing checks.

The subsequent quality work resolved those six lint findings, the twelve
formatting failures and the broader benchmark typing failures. Expanded Ruff
and formatting passed across 152 files, mypy checked all 32 benchmark sources,
and eighteen focused tests passed. Explicit test discovery now selects tests
and experiments instead of recursively importing archived evidence snapshots.
The corrected complete-suite run passed 717 Python tests, with seven explicit
skips, in 1,087.01 seconds. All 25 Rust tests passed. Expanded Ruff and
formatting, product mypy across 24 sources, benchmark mypy across 32 sources,
Cargo formatting and strict Clippy passed. The full gate used commit 14ab7a8.
Its [retained logs](full-gate/gate) include JUnit results. Five skips select
Windows-only checks, one selects the opt-in MCP comparison and one delegates
namespace launch coverage to integration tests. These skips are not passes.

The [expanded independent replay](matrix-run/verification-expanded.json)
verified 402 public operations across all 63 cells. Both first-response and
readiness-assisted boundaries independently passed the following original-case
expectations.

| Metric at each boundary | Passed | Expected |
| --- | --- | --- |
| Required strings | 228 | 228 |
| Actions | 144 | 144 |
| Exclusions | 282 | 282 |
| Structured table cells | 72 | 72 |
| Action states | 24 | 24 |

Six transitions, 45 stale-ID rejections, 63 blocked destinations and 63 closes
passed their raw-response replay. All 63 cleanup receipts show zero exit
status, survivors and remaining wrapper cgroups. The replay rechecked all
1,386 retained PID/birth identities. All 1,610 frozen files matched.

The held-out article-ad case still returns visible same-origin sponsor text.
All six historical exclusion failures across its two boundaries and three
rounds remain recorded under the earlier visible-content policy amendment.
They are not silently scored as passing exclusions.

Git archive bytes were frozen before execution. The two oracle JSON files
differ from the historical Linux copies only in line endings. Their normalized
bytes and parsed JSON values match. The three framework bundles and Next.js
build identifier are byte-identical. Both actual oracle hashes are retained.
The first launcher incorrectly mixed worktree and archive hashes and stopped
before any page. Its original failure remains in preserved-failures.

The full gate rewrote three runtime evidence receipts in its exported source
tree, as [recorded independently](full-gate/source-drift.json). Product source
and test source remained unchanged. The queued soak correctly refused that
changed tree before any cycle. A separate fresh export of the same commit is
now running the registered five-minute warmup and thirty-minute observation.
No sustained-memory result is claimed until its independent replay passes.

Three fresh release-test processes measured tokenizer initialization at
110.551, 104.394 and 107.336 ms. Parsing was 0.126–0.188 ms and encoding
0.387–0.587 ms on the small literal table fixture. The [raw profiles](phase-profile)
are diagnostics collected while other verification was active. They motivate
testing overlap with navigation and do not establish a controlled latency win.
