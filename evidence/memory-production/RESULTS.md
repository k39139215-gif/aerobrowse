# Untraced memory replication: results

12 December 2026, India time. **PASS for both independent, full-duration
Python-parent memory and browser-worker cleanup runs on this Linux/WSL fixture.**
Each completed five warmup minutes plus at least 30 measured minutes with
tracemalloc disabled and no allocation snapshots. The short no-workload control
is diagnostic only. No product code changed, no leak was proven, and no memory
improvement or production-readiness claim follows.

## Freeze and registered contract

- Frozen commit: `e4854c850abd00de0f59565a5a052df6e48fc304`.
- Source SHA-256: `ec22934f71aefa5416ee6755482638f5ffdb5d68f782a9956394437afa63d8b5`.
- Freeze manifest SHA-256: `e545fd1b03dd8a45eb9549af848e59129a4c2a5d7b7bb820651e9fa520de9ce1`.
- [CRITERIA.md](CRITERIA.md), the harness extension, failing-first receipts and
  completed checks were committed before the three acceptance/diagnostic runs.
  `freeze.json` records a clean tree and hashes all 843 tracked files. Every file
  matched after the runs and Git remained clean before evidence was archived.
- All 48 frozen files under `aerobrowse/` and `rust_core/` match the prior
  tracing-on experiment. Source hashes differ because the benchmark harness
  changed; this is not a product revision or dependency upgrade.
- Linux 6.18.58.1-microsoft-standard-WSL2, glibc 2.43, Python 3.14.4, using the
  existing `/home/kartik/aerobrowse-linux/venv/bin/python` and delegated-cgroup
  `scripts/run-portable-linux.sh` runner. The supported test configuration keeps
  the existing 256-task session setting; no product quota was raised.
- The control and workloads ran sequentially in separate Python processes.
  No benchmark/browser test ran concurrently. Output remained outside the
  checkout until final verification, under `../memory-production-20261212/`.

The decision function is unchanged from the earlier protocol. B is median
cleanup parent RSS in the first measured minute. Fail if any of the 30 minute
minima exceeds B by more than 2%; also fail if the final 15 minima have signed
pairwise concordance >=0.6 and a Theil-Sen slope projected over 30 minutes greater
than 1% of B. Cleanup threads/fds must be exactly flat, with zero descendants and
active sessions. Require all scheduled samples, <=30-second lateness, complete
per-cycle live-tree coverage, unchanged source and no runtime/cleanup error.
Control drift is never subtracted. No threshold changed after observing results.

## Side-by-side measurements

Byte counts are exact; percentages and times below are rounded for readability.
The tracing-on reference is the already published full workload in
[memory-soak/RESULTS.md](../memory-soak/RESULTS.md), not a new run.

| Measurement | Short untraced control | Untraced workload 1 | Untraced workload 2 | Prior tracing-on workload |
| --- | ---: | ---: | ---: | ---: |
| Total duration, seconds | 300.012 | 2,103.318 | 2,101.907 | 2,102.041 |
| Warmup, seconds | 0 | 300 | 300 | 300 |
| Measured duration, seconds | 300.012 | 1,803.318 | 1,801.907 | 1,802.041 |
| Browser lifecycle cycles, including warmup | 0 | 573 | 592 | 618 |
| Ten-second periodic samples | 31 | 211 | 211 | 211 |
| Allocation/GC snapshots | 0 | 0 | 0 | 8 |
| Baseline B, bytes | 43,352,064 | 86,564,864 | 86,552,576 | 131,268,608 |
| Maximum minute-minimum growth, bytes | 4,096 | 36,864 | 32,768 | 1,761,280 |
| Maximum minute-minimum growth | 0.009448% | 0.042585% | 0.037859% | 1.341737% |
| Final cleanup RSS, bytes | 43,356,160 | 86,601,728 | 86,589,440 | 133,025,792 |
| Late Theil-Sen slope, bytes/minute | 0 | 0 | 1,365.333 | 1,575.385 |
| Signed concordance | 0.4 | 0 | 0.847619 | 0.476190 |
| Slope projected over 30 minutes, % of B | 0% | 0% | 0.047324% | 0.036004% |
| Cleanup threads / descendants / fds / sessions | 2 / 0 / 10 / 0 | 3 / 0 / 10 / 0 | 3 / 0 / 10 / 0 | 3 / 0 / 10 / 0 |
| Maximum periodic lateness, seconds | 0.005424 | 0.023545 | 0.023356 | 0.010481 |
| Registered full-duration result | Ineligible: shortened | PASS | PASS | PASS |

All 497 and 507 post-warmup cleanup samples respectively, including the final
cycle beyond elapsed 2100 seconds, had exactly the resource counts shown. The
30-bin assessment contains 496 and 506 cleanup samples. Workload 2's final
cleanup is 36,864 bytes above B, slightly more than its final minute minimum's
32,768 bytes. It is not a zero-growth result: its late trend is positive, while
its projected magnitude remains well below the unchanged 1% trend threshold.

The control's 75 idle cleanups went from 43,347,968 to 43,356,160 bytes, a total
8,192-byte increase. Its table baseline is the first-minute median, not a
five-minute warmed baseline. `control/analysis.json` retains `success=false`,
`thirty_minute_gate_eligible=false` and the four expected full-protocol violations
(`shortened`, `missing_minutes`, `duration`, `sample_coverage`); analysis exit was
1. The five-minute diagnostic itself completed without an error and with all
31 requested samples. It supplies no independent 30-minute acceptance evidence.

## Browser process-tree memory

Each workload repeats create, navigate, fill Name, click Update, verify the
resulting page text, and close. Parent resources are sampled every ten seconds
and after every cleanup. During each cycle, summed parent/descendant RSS is
sampled every 100 ms and after navigate/fill/click. The largest complete sample
and its phase, timestamp and process counts are saved per cycle.

| Tree measurement, bytes unless noted | Workload 1 | Workload 2 |
| --- | ---: | ---: |
| Active-tree observations, including warmup | 21,788 | 21,842 |
| Cycles with complete live-tree coverage | 573 / 573 | 592 / 592 |
| Measured-window cycle peaks | 496 | 506 |
| Median measured cycle peak | 1,291,724,800 | 1,291,583,488 |
| Nearest-rank p95 measured cycle peak | 1,295,093,760 | 1,294,929,920 |
| Maximum measured cycle peak | 1,307,955,200 | 1,322,319,872 |
| First measured-minute median cycle peak | 1,290,727,424 | 1,291,849,728 |
| Last-minute median cycle peak, including final cycle | 1,291,587,584 | 1,292,226,560 |
| Reads interrupted by process disappearance | 3 | 4 |
| Access-denied RSS reads | 0 | 0 |

The racing reads were excluded from peak selection; every cycle still had a
complete live-browser observation. These are sampled maxima, not instantaneous
peaks. Summed RSS double-counts shared pages and is not unique physical memory.
The earlier tracing-on run did not collect tree RSS, so no tracing-on/off child
memory comparison is available. The predeclared parent thresholds are not
reinterpreted as a child-memory limit. Child memory is measured here; the gate
still covers parent growth and verified worker lifetime. A post-run process and
cgroup check found no memory-gate/worker/guardian processes or runner cgroups.

## Interpretation and retained failures

Compared with tracing on, warmed parent RSS was 44,703,744 and 44,716,032 bytes
lower. Maximum measured growth was lower by 1.299152 and 1.303878 percentage
points. Late slopes differed by -1,575.385 and -210.051 bytes/minute, respectively.
The previous snapshot diagnostic demonstrated resident overhead from snapshot
construction. The new untraced results are consistent with that observer effect,
but do not isolate every byte: the monitor also now samples process-tree RSS,
and the runs differ in cycle count and execution time. This is an instrumentation
comparison on the same host and unchanged product, not a product improvement.

The original failed `evidence/phase2/soak-verified-20261212.*` receipt and its
historical report remain unchanged. The old six-increase diagnostic would also
flag five windows in untraced workload 1; workload 2 has none. That detector has
no magnitude tolerance. These new registered passes do not reverse that earlier
failure or prove that tiny residual growth is bounded forever. No production
leak was established, so no product fix was made.

The independent post-run audit initially assumed all JSONL timestamps must be
globally ordered. Busy-tree rows are emitted at cycle completion but timestamp
the earlier sampled peak, so that assumption failed. `audit-initial.py` and
`audit-initial.txt` retain it. The corrected audit checks ordering within each
record kind and independently recomputes the registered RSS and cleanup checks.
No sample, threshold, harness or product file was changed to make it pass.

## Validation and reproduction

| Check | Result |
| --- | --- |
| Failing-first harness checks | Two missing monitoring capabilities, then two missing assessment checks; raw failures retained |
| Focused harness/provenance checks | 24 passed |
| Ruff check and format | Passed; 105 files formatted |
| Product / harness mypy | 23 / 1 source files passed |
| Full local Linux Python suite before freeze | 578 passed, 7 skipped in 1,212.82 seconds |
| Cargo fmt; locked all-target/all-feature Clippy, warnings denied | Passed |
| Cargo test --locked | 21 passed |
| Both full workload run/analysis exits | 0 / 0 |
| Raw-row, source and prior-receipt verification | Passed; 843 frozen files and 48 unchanged product files |

The full Python run included browser, framework, native integration and the
200-worker cleanup tests. Seven skips were five Windows-only tests, an opt-in
performance comparison, and the unit case delegated to namespace integration.
Exact skip reasons are in `post-run-verification.json`. The 200-worker and
security tests' newly produced evidence is saved as `leak-200-current.json` and
`runtime-current/`; their historical files were restored byte-for-byte before
freeze. Test counts overlap with focused checks and are not additive.

`run-pair.sh` and `verify.sh` preserve the exact commands. For a new replication,
check out the frozen commit with a clean tree, create a fresh external manifest
with `python -m benchmarks.phase2.memory_gate freeze <manifest>`, and invoke
`run control <manifest> <directory> --no-allocations --warmup 0 --seconds 300
--shortened`, followed by two independent `run workload <manifest> <directory>
--no-allocations` processes through the delegated-cgroup runner. Workload defaults
are 300 warmup and 1800 measured seconds. Run `analyze <directory>` only after
each process exits. Output directories and analysis files refuse overwrite.
`compare.py` and `audit.py` were run from the external directory beside the
`aero-speed` checkout before archiving; they require that layout and a still
frozen, clean tree. `RECEIPTS.json` hashes the archived files. Raw JSONL, summaries,
analyses, consoles, freeze manifest and independent verification are all retained.

Only the registered, untraced 30-minute Python-parent/worker-lifecycle replication
gate is closed. Hosted CI, macOS, Windows browser-isolation acceptance, a native
Rust memory soak, long-lived/concurrent sessions and indefinite boundedness were
not established. The separately requested expanded compatibility matrix remains
the next slice; the existing four framework tests passed but are not that matrix.
External review and full native typed-error parity remain open. Release status
stays **NOT_PRODUCTION_READY**. No push or merge was performed.
