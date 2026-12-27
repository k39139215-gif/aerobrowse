# Pruner and reliability continuation

12 December 2026, India time. Continued from c351a9b in the restored
codex/aerobrowse-rust-continuation worktree. Earlier uncommitted native-launcher,
comparison and generated documentation work remains preserved separately.
No push, merge, dependency upgrade or third-party source copying.

## Implemented and measured

See PRUNER.md, RUNTIME.md and DIAGNOSTICS.md for narrow contracts, failing-first
receipts and limits. The changes preserve fail-closed browser isolation, SSRF/DNS
pinning, tokenizer failures, hidden-content filtering and cancellation-safe shutdown.

- 22 shared Python/Rust pruner vectors. Real remaining issues: SVG/non-content and
  hidden image action labels; DOM SPA rules; mixed-case identity; Python mixed-case
  hidden inputs; hidden-title metadata. Hidden ancestors, ordinary hidden labels,
  relative URLs and ordinary title behavior already passed and were preserved.
- Per-session cumulative CPU budget with Linux cgroup and Windows Job Object
  accounting. Whole-worker OOM and startup CPU exhaustion retain stable errors.
  New sessions recover after historical aggregate OOM/PID events.
- Real blocked-worker termination, mid-action Chromium crash, 200-cycle counts,
  malformed stdio and bounded queue/resource regressions. Existing working paths
  received tests, not redundant implementation changes.
- Git metadata failures no longer break extraction/shared-load receipts. Git is
  optional, bounded to five seconds; unavailable revision is explicit and a
  deterministic source hash remains. No global Git/environment edits.
- Browser-suite regression fixed: network diagnostics subscribe to the broker's
  CDP session. Bounded redacted values replace unreliable page-event correlation.

All measurements are correctness/resource observations on this Windows/WSL machine.
No before/after speedup or memory reduction is claimed. The new runtime adds a
bounded watchdog; the existing rate/memory/PID caps were not increased.

## Soak policy and receipts

The script streams RSS/thread/process/fd samples every ten seconds and after every
navigate/fill/click/close cycle. Monitoring history is bounded; full raw history is
JSONL. Default duration is 1800 seconds. Explicit --shortened runs cannot close the
gate. Resource growth flags are retained through completion and force a nonzero
exit and a failed receipt; zero orphan processes alone cannot close the memory gate.

The first two shortened runs stopped on six-cycle RSS trends. Allocation tracing
showed short trends interrupted by plateaus, including interpreter timer/path and
JSON allocation growth; it did not establish a production memory leak. The final
rule checks six nondecreasing one-minute RSS minima after two warmup minutes with
at least three increases. Thread/process/fd checks use six equivalent cleanup
samples after five warmup cycles. No memory is forcibly collected or trimmed.

The full run also triggered this stricter-duration RSS rule. Its gate remains OPEN,
including if later samples plateau. The 30-minute receipt and raw rows are kept under
evidence/phase2/soak-verified-20261212.*. No claim of a clean 30-minute memory soak.

Intermediate soak-full and soak-final JSONL files were interrupted with SIGINT to
restart after runtime changes. They are incomplete diagnostic evidence, not passing
30-minute runs. The final soak began before the later startup error-classification
and diagnostics corrections; its parent imports that runtime once, while new workers
read current source. It is not an immutable-final-tree acceptance receipt. Focused
regressions cover those later changes. A fresh clean immutable-tree soak remains due.

## Validation scope

Required static checks and tests are recorded in the adjacent txt/XML files.
Counts overlap across focused and broad runs and must not be added as unique tests.
The initial broad browser run had five failures (missing four built framework
fixtures and the real diagnostics regression) and was interrupted after 78 passes
for diagnosis. Pinned npm assets and Next were then built locally; no fixture source
or package lock changed. frameworks-final.xml has six passes, including the wrapper's
two portable MCP cases. diagnostics-final.xml records a mistaken no-cgroup invocation
and its expected RESOURCE_ISOLATION_UNAVAILABLE failures, not a product regression.

No hosted CI or macOS execution in this session. Windows verified kernel worker
cleanup and CPU accounting, not browser isolation support. Full native typed-error
parity, external security assessment, broader compatibility/agent/policy work and
a clean final-source soak remain open. Engineering release status stays
NOT_PRODUCTION_READY.

## Validation receipts

| Command / receipt | Observed result |
| --- | --- |
| Ruff check and format | 105 files formatted; lint passed |
| mypy aerobrowse --ignore-missing-imports --check-untyped-defs | 23 source files passed |
| cargo fmt --check | Passed |
| cargo clippy --locked --all-targets --all-features -- -D warnings | Passed |
| cargo test --locked | 20 passed, including all 22 shared vectors |
| Locked native release build | Passed |
| python-latest.xml | 356 passed, 6 skips; 150 deselected (browser and separately measured 200-cycle test) |
| browser-final.xml | 148 passed, 1 opt-in performance-comparison skip; 363 deselected |
| python-final.xml | Earlier broad run: 356 passed, 6 skips; includes the 200-cycle test |
| security-final.xml | 54 passed, including browser egress/isolation |
| windows-runtime.xml | 12 passed, 7 Linux-only skips |
| mcp-adversarial.xml | 66 passed |
| frameworks-final.xml | 6 passed: four framework fixtures plus two portable MCP wrapper cases |
| hermetic-final.xml | 31 passed: shared vectors, soak monitor and Git-independent benchmarks |
| diagnostics-runtime-final.xml | 41 passed |
| leak-200-final.xml | 200 measured cycles after 3 warmups; flat cleanup counts |

Raw failures and environment mistakes are retained and explained above. The two
original WSL benchmark failures now pass without GIT_DIR/GIT_WORK_TREE settings;
metadata explicitly reports revision unavailable when WSL cannot follow the
Windows .git pointer. Current Windows Git revision and source hash are in source.json.

## Full-duration soak outcome

The run completed **1802.371 seconds and 455 lifecycle cycles**, with 180 periodic
samples. Every cleanup had zero descendants/active sessions, 3 parent threads and
12 file descriptors. Cleanup parent RSS went from 79,667,200 to 79,818,752 bytes
(+151,552 bytes, 148 KiB); its maximum was 79,818,752 bytes. The separate periodic
samples reached 79,826,944 bytes. Neither measure is a process-tree memory peak.
The declared RSS trend detector flagged growth, so exit status was 1,
success=false and thirty_minute_gate_closed=false. Later plateaus do not erase
that failure. Investigate allocation/cache/collector behavior on a frozen tree and
rerun before closing the gate; this observation alone does not prove unbounded leakage.

The final standalone 200-worker receipt passed in 102.44 seconds: exactly 2 threads,
0 child processes and 18 file descriptors at each measured cleanup. Absolute counts
differ from the standalone browser-soak process because pytest owns additional
resources; only equivalent states within each run are compared.

## Completion review

The pending broad browser/native-runtime run completed with 148 passes and one
explicit opt-in performance-comparison skip. No test failed. Its original raw
receipt is browser-final.xml; the separately retained comparison benchmark does
not turn that skipped benchmark into a fresh performance result.

Final source review found mixed-case identity still rejected in the native browser
broker. The owned HTTP exchange failed on all three mixed-case variants before
the correction and passed afterward, including exact payload/header handling and
continued rejection of unsupported encodings. native-encoding-before.txt and
native-encoding-after.txt retain both results; the latter has 21 Rust tests passing.
The existing typed/string error interfaces and NetworkPolicy controls are preserved.

Final Ruff lint/format, 23-source mypy, cargo fmt, strict all-target/all-feature
Clippy and locked release build passed. continuation-final.xml has 31 passes for
the shared vectors, soak monitor, exported-tree provenance and both formerly
WSL-Git-dependent benchmarks, without Git environment overrides. The native
release integration rerun is recorded separately in native-final.xml.
It passed 29 tests, including both native and CLI entrypoints and portable MCP.
The final test-only adjustment also bounds the owned HTTP server's wait; Cargo
tests, formatting and strict Clippy were rerun afterward with the same pass counts.

final-source.json records the source content hash after the broker correction.
The older source.json and soak provenance remain unchanged. The earlier 30-minute
RSS failure still leaves the memory gate open; no clean final-source soak was run
in this completion review. The native broker correction does not change the Python
worker lifecycle exercised by that failed soak. Hosted CI and macOS remain unrun.
