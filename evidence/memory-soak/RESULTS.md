# Frozen-tree memory gate: control and workload

12 December 2026, India time. **PASS for the registered 30-minute Python parent
memory and browser-worker cleanup gate on this Linux/WSL fixture.** Both runs
completed five warmup minutes plus at least 30 measured minutes, on the same
unchanged checkout. This is not zero RSS growth or a production-readiness claim.

The previous `evidence/phase2/soak-verified-20261212.*` run remains **FAILED** under
its original detector. Neither that receipt nor its historical report was edited.
The new criteria were committed before either full run; no control drift was
subtracted from the workload result and no threshold changed after observation.

## Freeze and provenance

- Frozen commit: `6f0e28d58d032e07110b012b4ae1e484c715a1a7`.
- Source SHA-256: `a09d217a2488b893b402eb0849997331d79aaff94fccb7c7d4f439be01cfa122`.
- Freeze manifest SHA-256: `0900a93b45aeb3b860f22f061d350c58489842e51471bf3c2a825dafa3271b29`.
- `freeze.json` records a clean Git status and hashes all 768 tracked files.
  Every frozen file matched after both runs; Git status remained clean before
  archiving this evidence. `post-run-freeze-verification.json` retains that check.
- Platform: Linux 6.18.58.1-microsoft-standard-WSL2, glibc 2.43, Python 3.14.4.
  Both runs used `/home/kartik/aerobrowse-linux/venv/bin/python` and the existing
  `scripts/run-portable-linux.sh` delegated-cgroup wrapper.
- `c95a18f` registered [CRITERIA.md](CRITERIA.md), the harness and regressions;
  `6f0e28d` saved their completed checks before freezing. `d83025d` preserved
  pre-existing CLI, documentation and comparison work unchanged. This experiment
  introduced no product-code fix, dependency update or raised resource limit.
- Run files were written outside the checkout, then copied byte-for-byte only
  after verification. `RECEIPTS.json` hashes the archived evidence. The original
  external files remain under `../memory-soak-20261212/` relative to the checkout.

## Registered decision and side-by-side results

Baseline B is the median cleanup RSS in the first measured minute. Assess the
30 measured minute minima. Fail on growth greater than 2% of B, or on a final
15-minute Theil-Sen slope projected over 30 minutes greater than 1% of B with
signed concordance at least 0.6. All cleanup thread/fd counts must be flat,
with zero descendants and active sessions. Every scheduled interval must exist;
lateness over 30 seconds, runtime errors or changed source invalidate the run.
See [CRITERIA.md](CRITERIA.md) for the exact protocol, including limitations.

| Measurement | No-workload control | Browser workload |
| --- | ---: | ---: |
| Total duration including warmup | 2,100.046 s | 2,102.041 s |
| Measured duration after 300 s warmup | 1,800.046 s | 1,802.041 s |
| Browser lifecycle cycles, including warmup | 0 | 618 |
| Ten-second periodic samples | 211 | 211 |
| Allocation/GC snapshots at 0, 300, ..., 2100 s | 8 | 8 |
| Cleanup samples within the 30 measured bins | 449 | 535 |
| Warmed baseline B | 42,323,968 bytes | 131,268,608 bytes |
| Largest measured minute minimum | 42,323,968 bytes | 133,029,888 bytes |
| Maximum minute-minimum growth from B | 0 bytes / 0% | 1,761,280 bytes / 1.341737% |
| Final cleanup RSS, including last cycle | 42,323,968 bytes | 133,025,792 bytes |
| Late Theil-Sen slope | 0 bytes/minute | 1,575.385 bytes/minute |
| Signed concordance | 0 | 0.476190 |
| Slope projected over 30 minutes | 0% of B | 0.036004% of B |
| Cleanup threads / child processes / fds / sessions | 2 / 0 / 10 / 0 | 3 / 0 / 10 / 0 |
| Maximum scheduled-sample lateness | 0.006902 s | 0.010481 s |
| Live traced allocation change, 300 to 2100 s | +1,336 bytes / 20 allocations | +27,570 bytes / 490 allocations |
| Tracer bookkeeping change, 300 to 2100 s | +512 bytes | +17,280 bytes |
| GC collections after warmup / uncollectable objects | 0 / 0 | 6 / 0 |
| Registered violations | None | None |
| Registered result | PASS | PASS |

The fixed 30-minute assessment ends at elapsed 2100 s. A final cleanup occurs
just beyond it in each run; the separate comparison also checks those rows.
All 450 control and 536 workload post-warmup cleanups, including the last cycle,
had the same resource counts. Raw periodic active-load samples are retained but
are not compared with idle cleanup counts. RSS is sampled parent memory, not
the peak memory of the complete browser process tree.

The control initialized the same imports, fixture server, session manager and
monitor, then waited without browser requests. The workload repeatedly created
a session, navigated the owned fixture, filled Name, clicked Update, verified the
resulting text and closed the session. Isolation, quotas, SSRF checks, DNS pinning,
hidden-content filtering and tokenizer behavior were unchanged.

## Interpreting the growth

RSS really increased; the passing outcome means it stayed within the registered
magnitude and late-trend tolerances. The control's flat RSS establishes that this
idle monitor/interpreter combination did not show corresponding resident growth.
It does not establish the cost of monitoring a much larger live object graph.

During workload warmup, cleanup RSS was 111,628,288 bytes just before the first
large snapshot at 300 s, then 131,252,224 bytes at the next cleanup. The registered
baseline is after this capture, as specified before running. Later large steps
also immediately followed the 600 s and 900 s snapshots. Live traced allocation
differences relative to 300 s were +19,753, +29,573, +23,251, +43,473, +33,312 and
+27,570 bytes. They fluctuated and decreased in the last two intervals. The final
largest positive sites were Python file opening (+11,006 bytes), HTTP date tuple
creation (+10,048 bytes) and asyncio timer handles (+2,880 bytes). These are
allocation locations, not a proof of which object owns or retains the memory.
No uncollectable objects appeared in any recorded GC generation.

A supplemental diagnostic, specified in [SNAPSHOT-DIAGNOSTIC.md](SNAPSHOT-DIAGNOSTIC.md),
paused browser work after five cycles and measured resources immediately around
eight calls to the same snapshot function. In the timed probe, its first capture
raised RSS from 111,435,776 to 133,808,128 bytes (**+22,372,352 bytes**) while live
traced bytes decreased by 2,686. A later capture added 1,232,896 RSS bytes with
no live traced-byte change. Every observation had zero browser descendants and
sessions. This directly demonstrates an observer effect in this environment.
Allocator retention following snapshot construction is a supported explanation
for the large steps, but the exact native allocation/allocator mechanism and
every byte of the full-run residual growth have not been isolated.

The first exploratory probe used ordinal snapshot labels in timing fields; its
raw receipt and source remain clearly labelled. The second uses real monotonic
timestamps. Both are short diagnostics, never acceptance evidence. Neither
forces garbage collection or trims the allocator. No production leak was proven,
so product code was not changed to suppress the measurement.

The old six-increase detector would still flag two windows of the new workload
minima. That fact is retained in `workload/analysis.json`. The old detector has
no magnitude tolerance; passing this prospectively registered protocol does not
mean passing that detector. The historical failure cannot be attributed to
tracemalloc, which that run did not use. Its exact cause remains unresolved.

## Verification and reproducibility

| Check | Result |
| --- | --- |
| Failing-first harness receipts | Missing harness, then missing interval-coverage check, retained unchanged |
| Focused harness/monitor/provenance tests before freeze | 21 passed |
| Final Ruff check and format | Passed; 105 files formatted |
| Product mypy | 23 files passed |
| Harness mypy | 1 file passed with explicit package bases and silent imported-module checking |
| Final Linux Python non-browser regression run | 404 passed, 6 skipped, 170 deselected |
| Cargo formatting | Passed |
| Clippy, locked, all targets and all features, warnings denied | Passed |
| Cargo tests, locked | 21 passed |
| Post-run frozen-file and historical-receipt verification | Passed |

The Python command excludes browser-marked tests and the separate 200-worker
test, which would overwrite its historical receipt. The six skips are five
Windows-only cases and one Linux namespace integration case. The full browser
suite, standalone 200-worker test and hosted workflows were not rerun for this
memory-only slice; the workload above exercised 618 real browser lifecycles.
Existing broader results remain in `evidence/pruner-reliability/RESULTS.md`.
The earlier expanded mypy invocation's errors in older benchmark modules remain
in `mypy-expanded-scope-before.txt`; these modules were not changed or declared
globally type-clean.

For a new pair, check out the frozen commit, require a clean tree, and create a
fresh external manifest with `python -m benchmarks.phase2.memory_gate freeze
<external-freeze.json>` using Git that can resolve the worktree. With delegated
cgroups, run `python -m benchmarks.phase2.memory_gate run control <manifest>
<new-control-directory>`, then the equivalent `run workload`. Both default to
300 warmup plus 1800 measured seconds. Analyze each with `python -m
benchmarks.phase2.memory_gate analyze <directory>`. Analysis refuses overwrite;
to recompute these archived results, copy raw run files and snapshots into new
directories without `analysis.json`. The adjacent check scripts record the exact
environment and verification commands used here. `comparison.json` is a compact
cross-check of both runs; `compare.py` records how it was constructed.

`smoke/` is a 21.12-second, five-cycle preflight on `preflight-freeze.json`.
It is explicitly shortened and does not close any gate. Only `control/` and
`workload/`, tied to `freeze.json`, supply full-duration acceptance evidence.

## Remaining limits

Only this declared Python-parent/lifecycle gate is closed. No hosted CI, macOS,
Windows browser-isolation acceptance or 30-minute native Rust soak was run.
Tracing covers parent Python allocations, not native allocations or child heaps;
child cleanup checks establish process lifetime rather than peak child memory.
Single-fixture sequential sessions do not establish indefinite boundedness,
long-lived tab behavior, concurrency or broader production workloads. External
security review, complete native typed-error parity and other previously open
product gates remain. Release recommendation stays **NOT_PRODUCTION_READY**.
No speedup or memory-improvement claim follows from these control/workload
observations. No push or merge was performed.
