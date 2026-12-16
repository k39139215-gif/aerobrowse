# AeroBrowse final continuation report · December 16, 2026

The continuation reached Phase 5 and stopped at its registered M2
compatibility gate. The engine prototype passed eight of eleven cases.
React, Vue and Angular failed, requiring **NO-GO**. M3 and M4 remain
unstarted. The failing results and original input files are preserved.
No product integration, push or merge occurred.

| Phase or milestone | Status | Commit | Evidence |
| --- | --- | --- | --- |
| 0 preflight | DONE | f73100a | [Execution and inventory](preflight/RESULTS.md) |
| 1 agent views | DONE | 659dd0f | [Regression, full gate and paging](agent-views/RESULTS.md) |
| 2 ad-frame amendment | DONE | 4c7cd5f | [Origin-specific results](ad-frames/RESULTS.md) |
| 3 baseline | DONE | e0982fc | [Recorded baseline](cold-start/baseline/README.md) |
| 3 cold-start optimization | DONE | b552d78 | [Equivalent outputs and timing spread](cold-start/RESULTS.md) |
| 3b Linux cold comparison | DONE after recovery | 5a60899, 713b011 | [Dated amendment](head-to-head/cold-2026-12-16/RESULTS.md) |
| CPU-budget gate recovery | DONE | 713b011 | [Failing-first fix and full gate](cpu-budget-recovery/RESULTS.md) |
| 4 existing footprint analysis | DONE | 5c0ebb4, ffed588 | [Historical per-process analysis](browser-footprint/RESULTS.md) |
| Follow-up Windows checks | DONE | c02f2ac | [Six targeted passes](verification-followup/RESULTS.md) |
| Follow-up MCP comparison | DONE | 45d318d | [Twelve workflows](verification-followup/RESULTS.md) |
| Follow-up CPU overhead | DONE | 1e0df46 | [Alternating measurements](verification-followup/RESULTS.md) |
| Follow-up process roles and allocations | DONE with limits | 0a9ddba | [Fresh measurements and replay](verification-followup/RESULTS.md) |
| Follow-up consolidated checkpoint | DONE | 3e76a45 | [Historical follow-up report](FOLLOWUP-REPORT-2026-12-16.md) |
| 5 registration | DONE | 974416b | [Design](engine-spike/DESIGN.md) and [criteria](engine-spike/PROTOCOL.md) |
| 5 M1 arena DOM | DONE | feb2ec2 | [Static scoring](engine-spike/m1/RESULTS.md) |
| 5 M2 compatibility | STOPPED / NO-GO | 1dccc5e | [Eleven-case result](engine-spike/m2/RESULTS.md) |
| 5 M3 and M4 | NOT STARTED | — | M2 stop rule applies |

The archived static baseline was 469.94 ms on Linux storage and 1,251.95 ms
on `/mnt/c`. The optimization retained identical outputs on all eighteen
browser fixtures and twenty-one static cases. No measured cold-fetch
improvement exceeded spread. The Linux-only cold amendment preserved all
252 results across twenty-one pages and three rounds. Its archived
medians were 416.034 ms for Turbo, 1,828.055 ms for Fidelity, 51.638 ms
for Obscura default and 552.602 ms for Obscura networkidle0. The amendment
retains per-page spread classifications. These are historical
measurements, with no new performance run during Phase 5 closeout.

The historical recovery gate passed 699 Python tests with seven skips,
22 Rust tests, Ruff, formatting, configured mypy, Cargo formatting and
strict Clippy. The follow-up separately closed six applicable Windows
checks and the opt-in MCP check. Those receipts do not change the
historical full-suite skip count. CPU overhead remained within spread.
Fresh process-role observations retained 378 verified outputs, 1,664
complete samples and 288 identified peak members. Historical roles
remain unknown where the original metadata was absent. The allocation
profile lacks retained raw pages and its own source digest.

The Phase 5 embedding comparison used five alternating rounds per option
and ten successful arithmetic probes. The selected QuickJS host had
2,177,024 bytes median idle tree PSS, compared with 44,979,200 bytes for
the installed complete Node/V8 host. Startup differences remained within
spread. These figures describe the two hosts and cannot establish page
memory, navigation speed or a bespoke V8 embedding result. Versions,
licences and complete linked-file footprints are in
[the comparison](engine-spike/ENGINE-CHOICE.md).

The saved M2 preflight records 53 passing tests and one existing namespace
integration-job skip. The eleven-case acceptance matrix then failed.
Forms, tables, lazy content and routing passed in both SSR and CSR modes,
including both route transitions and all twenty-four table-cell checks.
Each framework case returned none of its five required strings or six
actions. The [API inventory](engine-spike/m2/OBSERVED-APIS.md) records the
React operand error, missing Vue `SVGElement`, missing Angular
`performance`, and other attempted properties.

Closeout independently replayed all eleven scores, both transitions and
canonical JSON/Markdown token counts on thirteen outputs. Ten belong to
accepted cases and three remain rejected. All six frozen input hashes
and eleven experimental source files matched. Seventeen archived Linux
receipts matched their originals. Thirty-one receipt, source and licence
files matched staged Git blobs exactly. Scoped Ruff and formatting passed
for eleven maintained Python files. A post-run observation found no
remaining experiment processes or wrapper cgroups.

The assistant chose a 90-minute active implementation timebox. The
registration-to-M2 wall interval was 32.1125 minutes. Exact active time was
not instrumented. Angular's page success flag remained true despite a
console error, but its required-content score correctly failed. The timer
facade uses wall-clock deadlines, and only the host drain timeout uses a
monotonic clock. Original serialized HTML was not retained for independent
original-token recounting. These limits are recorded with the stopped
prototype.

The next known engine work would include the three framework bootstrap
failures, their missing actions and states, full framework interactions,
frames, open shadow DOM and all M4 acceptance work. First errors mask
later API needs, so a credible delivery-time estimate is unavailable.
Page-level peak PSS, one-process workloads, cold navigation below 300 ms
and 200 clean lifecycle cycles remain unmeasured. A candidate idle-memory
probe and one cleanup observation cannot substitute for those criteria.

Hosted CI for the local revision and macOS execution remain unverified.
The [known repository issues](KNOWN-ISSUES.md) remain out of scope.
The original reports, failed gates and earlier evidence packages remain
unchanged. [PROGRESS.md](PROGRESS.md) records the reached checkpoint.
