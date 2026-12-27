# Native repair head-to-head amendment · December 19, 2026

This amendment registers the controlled native repair comparison before its
run. It reuses the original head-to-head fixture order, rotation, scorer,
network policy, Linux cgroup wrapper, 60-second response deadline and
three-round spread rule from `evidence/head-to-head/CRITERIA.md`. Existing
reports, baselines and raw streams remain unchanged.

## Configurations and inputs

The four rotated configurations are the pre-repair native binary (N), Obscura
v0.2.9 default (D), Obscura v0.2.9 with `networkidle0` (J), and the repaired
native binary (A). N is the preserved binary built from source checkpoint
`4854c3e11ca0e4af21b1ae4830356771cf179244`, immediately before the output
thread repair, with SHA-256
`41ba85e1babd146a4dedb81802912cf913cc2ec7ed9b1290e073db140e07e6f8`. A is
the repaired native output-thread build with SHA-256
`7d000b27855b8f43267bff1e62dc3b291ca34c76b307fb5df6756b4087d85c30`, built
from source checkpoint `4d3639d`. Both
native binaries use the same installed Chromium 1255 executable and allow only
`127.0.0.1/32` for the owned fixtures. The Obscura executable and worker must
match the original hashes in CRITERIA.md.

Run all 21 existing pages in three complete rounds. Each cell gets one cold
navigation in a fresh process, with no warm calls. Rotate N, D, J and A left by
fixture index plus round index, matching the original rotation procedure. Use
the registered original scorer and preserve every raw response, latency,
quality score, PSS peak, process identity and cleanup receipt. Run from the
Linux filesystem with tracing disabled and only owned loopback servers. No
source, binary, fixture or security setting may change during collection.

## Run recovery record

The first benchmark launch could not create its cgroup and produced zero
observations. It is retained as a launch failure. The second completed 252
cells but the isolated export lacked the framework `index.html` files and
the complete Next.js build. Its saved responses are directory listings and
cannot be compared with the registered application fixtures. That run is
retained under `invalid-fixture-run/` and is excluded from all performance
claims.

The valid third attempt restored the exact ground-truth and held-out JSON
files, all three complete framework `dist` trees and the full Next.js
`.next` tree from the prior verified Linux export. A small server preflight
returned real React and Next.js pages before the full run. Their source hashes
are preserved with the run records. The registered score replay then passed
for all 252 responses.

## Analysis

Replay every response using the existing scorer. Report per-round results,
per-engine median and range, and separate original-fixture and held-out quality
counts. Classify each per-page pair with the registered range rule for N vs D,
N vs J, A vs D, A vs J, and N vs A. A performance difference inside observed
spread is inconclusive. Quality and latency are reported separately. This
measurement cannot establish general web performance or statistical
significance.

## Acceptance and stop rule

All 252 cells must have one successful result, complete valid PSS observations,
zero unresolved child processes, zero surviving process identities and no
remaining wrapper cgroups. The input hashes and source digest must match before
and after collection. Any failed cell or post-run check stops analysis and is
reported without retrying that observation. A later run, if needed, gets a new
directory and remains separate from this run.
