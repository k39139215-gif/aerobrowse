# Registered Phase 5 acceptance criteria

Commit this registration before engine builds, probes or workload runs.
Read-only environment and documentation inventory preceded registration.
The implementation timebox is 90 minutes of active work after this commit,
with an early stop at a failed milestone acceptance gate. Record actual
elapsed time. The duration is an implementation choice for this spike.

## Required verdict criteria

1. All eleven initial content cases pass the existing compatibility scorer.
   They are React, Vue and Angular CSR, plus forms, tables, lazy content and
   routing in SSR and CSR versions. Required strings and actions must be
   complete. Table cells, hidden exclusion and registered action states
   must match. Routing transitions must return their expected content and
   URL. Framework interaction evidence is reported separately and cannot
   be implied by an initial snapshot.
2. Hidden-content exclusion remains 100 percent on every registered case.
   Unsupported APIs or failed navigation cannot be counted as successful
   exclusion.
3. Each workload has one engine process and peak PSS under 100 MiB.
4. Cold navigation is under 300 ms. M4 uses three rounds with the original
   head-to-head cold/warm/PSS/process methodology, real token accounting
   and the existing spread rule. Keep errors and individual observations.
5. All navigation, script and fetch traffic uses NetworkPolicy and pinned
   DNS transport. Owned positive and negative SSRF checks must pass.
6. Two hundred open/close cycles leave flat thread, process and fd counts.
   Record every count and identify any initialization outside that window.

If criterion 1 is not met at the end of M2, stop and report NO-GO. Do not
start M3 or M4, retune fixtures, substitute a browser, or present remaining
performance criteria as passed. A NO-GO concerns this bounded prototype
and timebox. It does not prove that a complete engine is impossible.

## Candidate comparison and run controls

Record the expected claim as a limited embedding choice based on startup,
binary footprint and idle memory. Use at least five alternating rounds for
the two engine options, medians and ranges, real arithmetic evaluation,
fresh processes, readiness handshakes and cleanup. Report host/runtime
differences and retain complete linked runtime sizes. No throughput or
language-performance claim follows from this comparison.

Use Linux storage and existing fixture builds. Record CPU count, load,
versions, input hashes, source digest, successful work and errors. Run only
one workload at a time. Any command expected to exceed three minutes runs
in the background with file output and is polled.

Missing Web API observations are limited to attempted access paths. A
first error can mask later calls. Never claim the log is a complete list
of APIs a framework requires. Record both caught and uncaught diagnostics
where the host bridge can observe them.

## Milestones and commits

M1 implements bounded parse, arena DOM and serialization. Commit its red,
green and three static-SSR scoring receipts and result before M2.
M2 embeds the selected engine, timers, events and minimal policy-bound
fetch, then runs the eleven-case acceptance matrix. Commit its result and
missing-API inventory, even if the verdict is NO-GO. M3 covers iframe and
open-shadow content only after M2 passes. M4 measures all remaining
criteria only after the prior milestones pass.

Every milestone updates [PROGRESS.md](../PROGRESS.md) and has a local
commit. Record dependencies with exact version, origin, hash and licence.
No product integration, push, merge or dependency lock change is permitted.
