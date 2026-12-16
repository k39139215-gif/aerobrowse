# Cold-start results · December 16, 2026

**Phase 3 passed on resumption.** The same Next.js fixture became ready
with its existing dependencies on Linux storage. The full gate and the
explicit before/after equivalence checks passed. The earlier measurements
still establish no end-to-end cold-fetch improvement outside the observed
spread. No additional product change was needed during this resumption.

| Resumption check | Observed result |
| --- | --- |
| [Full Python suite](checkpoint-2026-12-16/gate/python/python.txt) and [JUnit](checkpoint-2026-12-16/gate/python/python.xml) | 694 passed, 7 skipped, 0 failures or errors in 1,110.21 seconds. |
| [Static gate](checkpoint-2026-12-16/gate/static/static.txt) | Ruff passed. 127 files formatted. 24 product and 11 benchmark files passed mypy. |
| [Rust gate](checkpoint-2026-12-16/gate/rust/rust.txt) | Cargo fmt, locked all-target all-feature Clippy with warnings denied, and all 22 locked tests passed. |
| [Equivalence](checkpoint-2026-12-16/equivalence-final/comparisons.json) | All 21 static cases and 18 browser fixtures matched the baseline at ebf35b7. 78 process results contained 118 audited snapshots. |
| [Focused rerun](checkpoint-2026-12-16/focused.xml) | Both previously failing Next.js tests and all 7 harness regression checks passed, 9 total. |
| Shared vectors and hidden elements | 38 Python vector cases and the Rust corpus passed. All 1,500 hidden-walk cases passed again in the full suite. |
| [Lifecycle](checkpoint-2026-12-16/regenerated/leak-200.json) | 200/200 observations with 2 threads, 16 descriptors and zero descendants. |

The seven skips remain the five Windows checks, the opt-in runtime comparison
and the host-specific network refusal check. Hosted CI and macOS were not run.
Earlier unrelated repository issues remain in [KNOWN-ISSUES.md](../KNOWN-ISSUES.md).

## Fixture startup investigation

The [mounted-dependency probe](checkpoint-2026-12-16/mounted-deps-probe/receipt.json)
failed to listen within 30.155 seconds and observed Node waiting in
`p9_client_rpc`. The [Linux-dependency probe](checkpoint-2026-12-16/linux-deps-probe/receipt.json)
listened in 1.212 seconds with the same Next.js 16.4.6 package and existing
build. The test deadline, oracles and product remained unchanged. This supports
mounted dependency I/O as the blocker. The two probes alone do not isolate
every possible effect of cache state or host load.

The dependency archive SHA-256 is
`1ee2f1f67efc0f0a54ef6e248dbfd2fed51f6ee646be080d905a33b0c21fa9d7`.
All 18,698 regular files and six symlinks verified after extraction, totaling
381,219,198 regular-file bytes. No package was installed or upgraded. Both
source exports used the Linux dependency directory. The earlier incomplete
recursive copy was left separate and unused.

The [input audit](checkpoint-2026-12-16/input-verification.json) checked 1,116
tracked and added files. 1,069 matched byte for byte and 47 differed only in
CRLF versus LF endings in the Git source export. There were no other content
differences. The 73-file product and benchmark source digest stayed
`b0520498d1dfa1eaaf09d70ff9d9f1880d572ff589779e5dbbf2ca6f94078e7a`
through the full gate. Regenerated runtime receipts are archived separately.

## Equality and independent token audit

The [harness](equivalence.py) uses common owned origins for the baseline and
changed exports, alternates their order by case, and preserves all content,
actions, tables, completeness hints and original/extracted token counts. It
normalizes elapsed time and random session, tab and generation IDs, retaining
static action ordinals and null generations. It recomputes only the serialized
metric after normalization. Before normalization, a separately constructed real
tokenizer checks every raw snapshot's canonical JSON tokens, byte size, Markdown
tokens and reduction percentages. Initial browser results, ready snapshots and
both routing transitions matched. Ready snapshots also met the unchanged truth.

The first attempt stopped on a harness normalization bug for a static action
with a null generation. A failing regression reproduced it before correction.
The original attempt and the final complete run are preserved in separate
directories. The five initial missing-audit failures and the later action-ID
regression are archived with the seven passing harness checks. These are
harness development receipts. No product observation was discarded or replaced
in a performance comparison.

[Verification and receipt hashes](checkpoint-2026-12-16/verification.json)
identify the completed run. Phase 3b follows with fresh cold-only measurements.
The original head-to-head remains unchanged.

## Historical stopped checkpoint from December 14, 2026

**STOPPED at 00e9953.** The full Python suite failed twice during startup
of the Next.js fixture. Neither failing test reached AeroBrowser construction.
The three-round cold comparison did not establish a fetch latency improvement.
Prewarming reduced time spent on a small first MCP envelope after idle, and
sharing the verified TLS context reduced the cost of a second context lookup.

## Gate and remaining work

| Check | Observed result |
| --- | --- |
| [Ruff and mypy](checkpoint-2026-12-14/static.txt) | Configured lint passed, 126 files formatted, 24 product and 11 benchmark files passed type checking. |
| [Rust](checkpoint-2026-12-14/rust.txt) | Cargo fmt, locked all-target all-feature Clippy with warnings denied and locked tests passed. 22/22 tests including the shared corpus. |
| [Python log](checkpoint-2026-12-14/python.txt) and [JUnit](checkpoint-2026-12-14/python.xml) | 694 collected, 685 passed, 7 skipped, 2 failed, 0 errors. Pytest reported 1,356.29 s and exited 1. |
| New tests and shared vectors | 11/11 startup checks passed. All 1,500 hidden DOM comparisons and 38/38 Python vector cases passed. |
| [Lifecycle](checkpoint-2026-12-14/leak-200.json) | 200/200 observations at 2 threads, 16 file descriptors, 0 descendants. |
| Compatibility | All 14 paired-feature browser truth checks and 14 static escalation checks passed. Both framework groups passed 3/4. Full output equivalence across 18 fixtures and 21 static cases remains unverified. |

Both failures raised `Next startup timed out` from the unchanged 30-second
[fixture startup check](../../tests/compatibility/test_frameworks.py#L78).

- `test_framework_controlled_state_and_targets[nextjs]` took 30.038 seconds.
- `test_framework_escalation[nextjs]` took 30.061 seconds.

The source and framework builds were on the Linux filesystem. The existing
fixture node_modules linked to the Windows checkout on /mnt/c as in Phase 1.
The build ID and three app bundle hashes matched the original comparison.
The two timeouts show that the server failed to accept connections in time.
They do not establish why. The seven skips cover five Windows tests, the
optional runtime comparison and one host-specific network refusal case.

The [driver](checkpoint-2026-12-14/driver.txt) ran the saved
[validation scope](../head-to-head/validate.sh) in a disposable WSL copy.
The Python command used the same delegated 256-task wrapper, venv, native
binary and pytest arguments, with a writable output directory for the
unprivileged test process. [Source and receipt hashes](checkpoint-2026-12-14/verification.json)
identify the 73-file source digest and the generated files. Of 1,083 checked
files only the namespace, private tmpfs and lifecycle JSON changed in the
Linux test tree. New copies are archived here. The originals were preserved.
Git whitespace checks passed for code and authored Markdown. Some raw logs
and JUnit traces contain whitespace reported by Git. Their bytes are preserved.
See [known issues](../KNOWN-ISSUES.md) for the earlier out-of-scope findings.

**Resume at the failed gate.** Check startup of the existing Next.js build
with the same pinned dependencies on Linux. Retain the 30-second deadline
and unchanged oracle. The full gate and the two explicit before/after
output comparisons are required before Phase 3 can be marked done. Phase 3b
and Phase 4 did not run. Original head-to-head results are unchanged. No
hosted CI or macOS run, push or merge.

## Linux import profile

The [baseline](baseline/README.md) was committed as e0982fc before editing
product code. All 1,081 files in the Linux export checked against the recorded
manifest at ebf35b7. The original HTTPS cold medians were 469.94 ms on Linux
and 1,251.95 ms on /mnt/c. Instrumented Linux imports took 201.58 ms and
explicit tokenizer initialization took 209.26 ms. Use the fresh paired
measurements below to assess the change.

Three [Linux traces per entry point](checkpoint-2026-12-14/traces/) used
Python 3.14.4 with -X importtime. Times are inclusive in milliseconds. Nested
rows overlap. Import instrumentation adds overhead and changes attribution
according to import order.

| Direct static path | Median | Min–max | Parent or observation |
| --- | ---: | ---: | --- |
| aerobrowse.engine | 205.77 | 199.74–241.64 | Root after json and ssl |
| aerobrowse.turbo | 97.16 | 87.99–119.83 | Engine |
| bs4 | 96.06 | 86.96–117.66 | Turbo |
| soupsieve | 53.97 | 46.69–54.38 | Within bs4.css |
| soupsieve.css_parser | 50.53 | 44.94–51.78 | 37.09 ms median self time |
| aerobrowse.security | 63.72 | 56.46–69.37 | Engine |
| concurrent.futures | 32.15 | 31.24–40.48 | Includes logging and traceback |
| http.client | 18.22 | 15.40–18.25 | Network transport |
| aerobrowse.tokens | 34.31 | 34.23–46.34 | Engine |
| importlib.metadata | 18.06 | 17.29–19.37 | Tokenizer package version |
| tiktoken | 3.80 | 3.77–17.33 | Import only, vocabulary load separate |

The separate public SDK traces showed observability at 64.44 ms including
logging at 32.45 and psutil at 22.95. The SDK still needs telemetry and resource
checks. The head-to-head uses the direct engine. Reproduce the traces from
inside the baseline Linux export using fresh interpreters.

```sh
python -X importtime -c 'import json, ssl; from aerobrowse.engine import AeroBrowser; from aerobrowse.security import NetworkPolicy, SafeTransport, _PinnedConnection; from aerobrowse.tokens import encoding' 2> before.imports
python -X importtime -c 'from aerobrowse import AeroBrowser; from aerobrowse.security import NetworkPolicy' 2> sdk.imports
```

## What changed

- Turbo imports the parser after the response arrives. DNS pool construction
  waits until a hostname needs resolution. Tokenizer imports and version
  discovery move to first use. A successful static fetch still pays for the
  parser and tokenizer. The import timing alone cannot show a fetch win.
- A daemon starts the bundled cl100k_base load at Turbo fetch, before live
  engine startup and in the supervised SDK parent. MCP lifespan starts the
  same warmup without creating a browser worker or session. A process lock
  serializes the in-memory encoder cache. Real measurement retries a failed
  background load and reports TOKENIZER_ERROR if unavailable. The direct
  engine no longer attempts to measure a tokenizer failure a second time.
  Checksums, exact tokenization and the offline vocabulary remain in place.
- Explicit worker preparation no longer constructs Fidelity. Default HTTPS
  connections share one lazily created verified SSL context per process.
  Socket pools, authorization, hostnames, policy checks and pinned addresses
  remain separate. Tests with a custom certificate use a local override.
- The [1,500-case test](../../tests/test_hidden_walk.py) compares matching
  node identities and the remaining DOM after nested removal with the former
  CSS selector. It passed before the changes. Filtering code stayed unchanged.
  No pickle cache, dependency, browser flag or isolation change was introduced.

## Three alternating Linux rounds

[Raw measurements](checkpoint-2026-12-14/timing/cold.jsonl) · [Run output](checkpoint-2026-12-14/timing/report.txt) · [Harness](compare.py) · [Spread rule](../head-to-head/CRITERIA.md)

Each cell shows the median and [minimum, maximum] in milliseconds across
three fresh processes. Both arms used Linux sources, the same Linux venv,
the baseline multilingual body and a common owned origin per protocol. The
server slept 50 ms before sending headers on the delayed path. Timing starts
before launching Python and ends on return from the direct engine fetch.
Before/after order alternated by round. A third control rotated position and
used the changed code with only Turbo prewarming disabled in that child.
No samples were discarded. One-minute load ranged from 0.45 to 0.80.

| Loopback | Before | After | After with overlap off | Both comparisons |
| --- | ---: | ---: | ---: | --- |
| HTTP | 579.16 [510.98, 1284.23] | 687.78 [618.19, 1547.86] | 577.69 [541.49, 1053.09] | Within spread |
| HTTP + 50 ms | 662.27 [606.92, 1136.54] | 609.31 [495.37, 1059.61] | 573.77 [548.01, 918.53] | Within spread |
| HTTPS | 592.98 [541.78, 1315.74] | 582.39 [513.76, 743.28] | 620.35 [550.12, 664.32] | Within spread |
| HTTPS + 50 ms | 583.59 [570.24, 925.11] | 809.92 [540.11, 826.91] | 712.96 [670.15, 1142.84] | Within spread |

No supported end-to-end speedup or slowdown, including the overlap-only
comparison. Ranges that overlap or a median difference no larger than the
larger range count as noise. The four cold cells and the separate profile
cell produced equal payloads within each cell after excluding elapsed time,
random session ID and the derived serialized measurement. This one document
cannot establish 18-fixture and 21-case equivalence.

| Separate probe | Before | After | Result |
| --- | ---: | ---: | --- |
| MCP first envelope after 500 ms idle | 300.08 [277.31, 360.26] | 0.84 [0.72, 1.33] | Lower outside spread |
| MCP lifespan entry | 0.11 [0.06, 0.18] | 1.03 [0.81, 7.81] | Within spread |
| First TLS context | 8.89 [8.03, 11.55] | 10.37 [9.03, 13.28] | Within spread |
| Second transport context lookup | 7.749 [6.400, 7.804] | 0.0039 [0.0022, 0.0040] | Lower outside spread |

All six MCP envelopes contained 30 tokens. The encoder was ready in 3/3 new
probes and 0/3 old ones. This measures a small in-process envelope after an
idle window. It excludes handshake, browser launch, navigation and IPC. The
second TLS lookup covers reuse only. See the raw file for all 48 observations.

Run from the changed checkout with the prepared Linux Python. The second
command only replays the saved observations.

```sh
PYTHONPATH="$PWD" python evidence/cold-start/compare.py /absolute/linux/before /absolute/linux/after /tmp/new-cold.jsonl
PYTHONPATH="$PWD" python evidence/cold-start/compare.py evidence/cold-start/checkpoint-2026-12-14/timing/cold.jsonl
```

## Regression evidence

[Initial failing tests](checkpoint-2026-12-14/red.txt) · [Additional failures](checkpoint-2026-12-14/extra-red.txt) · [Envelope regression replay](checkpoint-2026-12-14/final-red.txt) · [Focused run](checkpoint-2026-12-14/focused2.txt)

Seven new tests initially failed, including four concurrent first users
building four separate encoders. Three more failed on live and supervised
startup and thread creation failure. A later direct-envelope test replayed
against the original source also raised an unhandled error. Its initial
standalone invocation missed the site fixture, then used the same conftest.
The first [development run](checkpoint-2026-12-14/focused.txt) assumed that a
literal IP would keep the thread-pool module unloaded even after tokenization.
The [tokenizer trace](checkpoint-2026-12-14/token.imports) showed that tiktoken
also imports it. The corrected assertion checks whether AeroBrowse created a
DNS pool. The focused rerun passed 112 tests with one skip. Those tests overlap
the full suite.
