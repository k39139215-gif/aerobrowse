# Verification renewal amendment · December 17, 2026

The allocation renewal and full-duration Python memory renewal passed their
scoped checks. The full native Rust compatibility matrix then failed structured
table extraction. Work stopped at that gate. The native memory/lifecycle soak
remains unrun. All original December 16 and December 17 audits and earlier raw
observations remain preserved.

This dated amendment updates only G09 to G12 from the
[gap inventory](../verification-gaps-2026-12-16/RESULTS.md) and its
[classification amendment](../verification-gaps-2026-12-17/RESULTS.md). Other
inventory entries retain their previously recorded evidence scope. An unrun
check establishes no inability to perform or pass it.

| ID | Renewed status | Observation and remaining uncertainty |
| --- | --- | --- |
| G09 · Full-duration Python memory | PASS for frozen source b08cb39 | [Results and replay](memory/RESULTS.md). After five warmup minutes, 1,800.806 measured seconds and 586 complete browser cycles including warmup. Maximum minute-minimum RSS growth was 4,096 bytes, or 0.004995%, with zero late slope and concordance. Post-warmup cleanup stayed at three threads, ten fds, zero descendants and zero active sessions. This is one current-source observation. |
| G10 · Full native Rust compatibility matrix | MEASURED / FAILED | [Results and replay](native/RESULTS.md). All 63 page/round cells completed. Both table cases failed at both boundaries in all three rounds, with 0 / 72 structured table expectations at each boundary. All 177 exact Markdown token checks passed. The result applies to the frozen 2cf0d03 source and recorded binary. |
| G11 · Native memory and lifecycle soak | UNRUN after failed G10 gate | The renewal protocol requires compatibility before the next native soak milestone. No native duration, memory-growth or sustained-lifecycle result was collected. This status follows the observed table failure and supplies no architectural ceiling. |
| G12 · Allocation replay and provenance | NEW PROFILE PASS, historical recovery unresolved | [Results and replay](allocations/RESULTS.md). All 21 raw responses, exact Markdown/canonical JSON counts and four allocation stages replayed. All 1,468 frozen files matched at start and end. The inspected original directory, log and exit did not contain its missing raw pages or boundary hashes. Other recovery sources remain unexhausted. |

The allocation observation was committed in `3b79201` after preparation in
`cd15d37`. The full Python memory observation was committed in `80ddaa5` after
registration in `b08cb39` and the active-job checkpoint in `2c670bb`. Native
matrix preparation was committed in `2cf0d03` before its build and collection.
The failed native observation was committed in `db1eb54` and is indexed in
[PROGRESS.md](../PROGRESS.md). No product or dependency changed.

The Python memory replay checked all 1,489 frozen files, 211 scheduled samples,
586 complete PSS peaks and fourteen saved data-file hashes. None of 9,377 observed
process identities survived, and no runner cgroup remained. Median measured
cycle-peak PSS was 630,213,632 bytes. Sequential sampling may miss brief peaks,
and 691 incomplete PSS observations were excluded. The two older independent
replication runs remain separate evidence. No indefinite stability or
memory-improvement claim follows from this renewal.

Native replay checked all 1,515 frozen files, all six original fixture input
hashes and 65 matrix data-file hashes. All 63 cleanup receipts report zero exit,
no survivors and no remaining wrapper cgroup. Full PID/birth-time lists were
omitted from those native receipts, which limits cleanup reconstruction. Native
canonical JSON metrics are absent because no snapshot carried that field.
Historical article-ad sponsor exclusions remain separately reported under the
existing policy amendment. The actual gate failure is structured table extraction.
Finalization [rechecked all 90 archived data-file hashes](native/finalization/receipt-checks.json)
and retained the [focused test and static-check output](native/finalization/checks.json).

The Phase 5 experimental engine remains stopped at its existing M2 gate. Native
Chromium framework passes in this renewal do not change that separate result.
No product repair, native soak, M3 or M4 workload ran after the failed native
matrix. Any later repair needs to preserve the original failures and demonstrate
the same unchanged table expectations before this renewal can report acceptance.
