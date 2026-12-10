# Benchmark evidence

The default controlled suite compares AeroBrowse Turbo and Fidelity on local
synthetic fixtures. It does not compare AeroBrowse with another browser.

The Obscura head-to-head workflow builds a pinned Obscura source revision and
runs both engines against the same loopback fixture corpus. It records raw
samples, cold-process wall time, sampled process-tree RSS, output tokens and
exact fixture-marker recall. The benchmark intentionally uses AeroBrowse
Fidelity rather than Turbo so both sides execute JavaScript in a browser engine.

The cold harness measures fresh processes. The warm-session harness keeps a
long-lived AeroBrowse worker and Obscura MCP server alive across repeated
requests. AeroBrowse Fidelity is measured separately from default Auto mode
(Turbo first, Fidelity escalation when required). The warm comparison records
first-use setup and steady-state navigation-plus-Markdown latency, output
tokens, marker recall and sampled process-tree RSS.

The warm run uses synthetic loopback fixtures, not real-world sites, and does
not measure click/fill, screenshots, authentication, proxy behavior or
concurrency. Marker recall is a deterministic fixture contract, not a general
semantic-quality score. AeroBrowse's Fidelity snapshot returns more metadata
than Obscura's Markdown-only call, so extraction sub-times are not a
like-for-like parser microbenchmark. Do not turn these results into a
universal ranking.

The warm-session workflow is triggered by pushing to either the
phase2/warm-session-benchmark or phase2/benchmark-auto-mode branch. It builds
Obscura from the pinned revision in
.github/workflows/warm-session-benchmark.yml and uploads raw JSON evidence.
