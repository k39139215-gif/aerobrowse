# Benchmark evidence

The default controlled suite compares AeroBrowse Turbo and Fidelity on local
synthetic fixtures. It does not compare AeroBrowse with another browser.

The Obscura head-to-head workflow builds a pinned Obscura source revision and
runs both engines against the same loopback fixture corpus. It records raw
samples, cold-process wall time, sampled process-tree RSS, output tokens and
exact fixture-marker recall. The benchmark intentionally uses AeroBrowse
Fidelity rather than Turbo so both sides execute JavaScript in a browser engine.

The first harness measures cold process starts only. It does not measure warm
persistent sessions, real-world sites, click/fill, screenshots, authentication,
proxy behavior or concurrency. Its marker-recall metric is a deterministic
fixture contract, not a general semantic-quality score. Do not turn these
results into a universal ranking.

The workflow is triggered by pushing to the
benchmark/obscura-head-to-head branch. It builds Obscura from the pinned
revision in .github/workflows/obscura-head-to-head.yml and uploads the raw
JSON receipt as a workflow artifact.
