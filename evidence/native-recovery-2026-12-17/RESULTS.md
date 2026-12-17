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

The complete 21-page, three-round matrix and repository-wide acceptance gate
are pending at this candidate checkpoint. No overall compatibility, speed or
memory result is claimed here. The earlier failed matrix remains preserved.

The broader Ruff probe reproduced the six existing findings in integration
examples. Those are recorded in the retained log for the following quality
milestone. They are not represented as passing checks.
