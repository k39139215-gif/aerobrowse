# AeroBrowse verification and measurement follow-up · December 16, 2026

The available verification and measurement follow-up is complete. The six
previously skipped applicable Windows checks passed, the opt-in MCP
comparison passed, CPU-overhead measurements completed, and current
process-role and Python-allocation observations are archived. The product
and isolation settings remain unchanged from the passing recovery.

The final measurement milestone is `0a9ddba`. Hosted CI for this local
revision and macOS execution remain unavailable. Phase 5 is deferred by
the user's choice to finish verification and measurement gaps first.
No push, merge, dependency addition or memory reduction was performed.

| Work | Status | Commit | Result |
| --- | --- | --- | --- |
| Phase 0 preflight | DONE | f73100a | Execution and pending-work inventory |
| Phase 1 agent views | DONE | 659dd0f | Regression, gate and independent paging/token experiment |
| Phase 2 ad-frame amendment | DONE | 4c7cd5f | Both origin-specific cases passed, historical failure retained |
| Phase 3 baseline | DONE | e0982fc | Recorded before optimization |
| Phase 3 cold-start work | DONE | b552d78 | Output equivalence passed, timing changes within spread |
| Phase 3b Linux cold comparison | DONE after recovery | 5a60899, 713b011 | All 252 cold results preserved with the failed gate and separate recovery |
| Phase 4 archive analysis | DONE | 5c0ebb4, ffed588 | Replayed 63 historical peaks and 945 members |
| Follow-up registration | DONE | 1b5fd13 | Scope committed before follow-up work |
| Follow-up Windows checks | DONE | c02f2ac | Six passes, zero skips |
| Follow-up MCP comparison | DONE | 45d318d | Twelve verified workflows, zero errors |
| Follow-up CPU overhead | DONE | 1e0df46 | Five alternating rounds per arm, 310 verified navigations |
| Follow-up process roles | DONE | 0a9ddba | Eighteen cells, 378 scored outputs, 1,664 complete samples |
| Follow-up Python allocations | DONE with limits | 0a9ddba | Four-stage profile, raw pages not retained |
| Follow-up hosted CI and macOS | UNAVAILABLE | 0a9ddba | Read-only access evidence saved |
| Phase 5 engine feasibility spike | DEFERRED | — | No engine work started |

The [current progress](PROGRESS.md) and
[detailed follow-up](verification-followup/RESULTS.md) link individual receipts.
The [earlier continuation report](CONTINUATION-REPORT-2026-12-16.md) remains
unchanged as a historical checkpoint.

## Verification results

The prior complete recovery gate passed 699 Python tests with seven skips,
all 22 Rust tests, Ruff, formatting, configured mypy, Cargo formatting and
strict Clippy. The follow-up gives those seven applicable skipped checks
separate receipts. Windows passed six checks in 2.29 seconds. The Linux
opt-in MCP check passed in 66.87 seconds, covering six workflows per backend.
These are separate runs with different environments. The historical
full-suite result has not been relabelled as a zero-skip run.

Four classifier tests passed after preserved failing-first cases. Five
maintained Python evidence scripts passed Ruff and formatting. Independent
Node replay checked 75 receipt hashes, 22,917 member readings, every process
sample, peak selection, six memory summaries and all 378 fixture scores.
A separate Python replay independently audited real tokens on all 688
retained CPU and process-probe outputs, CPU output equivalence and eight
metric summaries. All 75 hashes also matched the exact staged Git blobs.

The historical Phase 4 replay passed again. All 27 original comparison
files and 14 recovery receipts remain intact. The full 18-minute product
gate was not repeated for these evidence-only changes. Product code,
regular tests, dependencies, browser flags and isolation are unchanged
from c78c3f7. Earlier repository-wide diagnostics remain outside the
configured gate and are recorded in [KNOWN-ISSUES.md](KNOWN-ISSUES.md).

## CPU-accounting cost

The Linux comparison alternated before source 8b61d1a and after product
c78c3f7 over five rounds each. Every fresh public SDK process performed
one cold and 30 warm static navigations. All 310 results and 310 server
requests verified. No protection was disabled.

| Metric | Before median [minimum, maximum] | After median [minimum, maximum] |
| --- | --- | --- |
| Cold SDK ms | 645.410 [608.022, 785.969] | 652.886 [467.302, 817.973] |
| Launch to first result ms | 911.031 [862.016, 1230.706] | 949.716 [643.560, 1122.610] |
| Warm SDK ms | 11.819 [10.979, 13.194] | 11.739 [7.654, 12.534] |
| Resource check microseconds | 218.701 [147.334, 258.429] | 294.675 [135.873, 297.893] |

Every comparison is within observed spread. This experiment establishes
no detectable end-to-end latency change. In a separate parent cProfile
observation of 50 warm calls, 100 resource checks accounted for 74.279 ms
cumulatively within a 794.022 ms profiled interval. The CPU helper accounted
for 31.635 ms across 108 calls. Those overlapping times must not be added.
The parent profile cannot attribute a runtime-wide limiter.

The initial profile failed to write because of harness output ownership.
Only the separate untimed profile was rerun after correcting ownership.
All measured latency rows and both failure and recovery logs are preserved.

## Current process footprint

Three fixtures ran through direct-engine and supervised SDK paths for three
rounds each. Each fresh cell performed one cold and 20 warm navigations.
The sampled peak trees had 15 processes in every direct cell and 17 in
every SDK cell. All closed with zero remaining children or wrapper cgroups.

| Fixture | Direct peak PSS median [minimum, maximum] MiB | SDK peak PSS median [minimum, maximum] MiB |
| --- | --- | --- |
| forms-ssr | 587.786 [586.227, 589.609] | 639.296 [638.646, 641.787] |
| same-frame-ssr | 612.913 [609.186, 613.521] | 658.383 [655.937, 665.671] |
| angular | 928.554 [925.512, 951.576] | 946.906 [940.147, 952.512] |

The [role breakdown](verification-followup/roles/BREAKDOWN.md) selects an
actual median tree for each cell group and includes every member. All
288 members across retained peaks have supported role assignments.
For direct forms-ssr, the Python parent used 81.021484 MiB, the Playwright
Node driver 123.371094 MiB, the browser main process 103.501953 MiB and
three renderers 152.606445 MiB. Remaining roles and individual PIDs are
included in the linked table.

Two classification errors were corrected from saved metadata. A
`node-MainThread` name had hidden the Playwright driver's identity. One
startup shell was named `chromium` while its executable was `/usr/bin/dash`
running AeroBrowse's launcher. Raw labels and failed checks remain
preserved, and no measurement was rerun for either correction. All 12,104
readings of the actual browser executable showed private network and
mount namespaces. Sequential sampling can miss brief peaks.

These current observations cannot recover the December 13 descendant
roles. They do not measure removable savings or isolate a causal
direct-versus-SDK memory cost. No flag or process boundary changed.

## Parent allocation profile

The separate tracemalloc observation started before engine import and
recorded four stages during 21 forms-ssr navigations. The harness checked
success, form text and hidden-marker exclusion, followed by zero children
after close. After 21 calls, live traced Python allocations were 38,732,890
bytes and the traced peak was 44,870,094 bytes. Tracer overhead at that
snapshot was 26,362,384 bytes.

The largest filename-attributed live allocations were frozen import
machinery at 15,149,287 bytes, `tokens.py` at 8,055,818 bytes and `base64.py`
at 3,952,996 bytes. These identify candidates for future investigation.
They establish neither a leak nor a safe reduction. Native tokenizer,
Node and Chromium allocations are outside this tracer's scope. Traced
bytes must not be added to separate untraced PSS observations.

This harness retained allocation snapshots and its log, but did not retain
page outputs or source digests at both run boundaries. Independent token
and scorer replay for these 21 calls is unavailable. Archival rechecked
the Linux export digest against the role run. The
[allocation verification](verification-followup/allocations/verification.json)
records those limits.

## Existing cold comparison and MCP scope

The [cold-only Linux amendment](head-to-head/cold-2026-12-16/RESULTS.md)
remains unchanged. Its medians over the same 21 pages and three rounds
were 416.034 ms Turbo, 1,828.055 ms Fidelity, 51.638 ms Obscura default
and 552.602 ms Obscura networkidle0. Per-page spread classifications
remain authoritative. These results still show substantial gaps, and
the follow-up makes no new cold-engine speed claim.

The MCP comparison uses one tiny owned form, forced Chromium, a fresh
server/session and concurrency one. Five post-warmup runs per backend
gave workflow medians of 4,058.244 ms Python and 3,562.930 ms native. The
gap is smaller than the larger within-arm range. No runtime profile was
recorded for that comparison, so causal attribution remains inconclusive.
No language-only speed or general API-parity claim follows.

## Remaining constraints

Read-only GitHub inspection found successful main runs at other commits.
The API returned HTTP 422 for local checkpoint 1e0df46. The no-push rule
leaves these local changes without a hosted checkout. The local SSH
directory had only `known_hosts`, with no configured target, and no
usable macOS runtime was established. The
[access receipt](verification-followup/platforms/access.json) records this
bounded inspection. Hosted CI and macOS remain unverified.

The existing Windows environment emitted dependency and pytest configuration
warnings. They are retained in its receipt. The six passing contracts do
not establish Windows browser support. Footprint reductions remain
unimplemented and unmeasured, and Phase 5 remains deferred. The earlier
package, original comparison results and all failed receipts are preserved.
