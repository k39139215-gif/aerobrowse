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
The first complete-suite launch's collection and output-permission failures
remain retained, and its corrected rerun is pending. The full-duration native
soak is registered separately before execution.
