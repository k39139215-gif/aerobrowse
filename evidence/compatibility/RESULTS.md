# Measured compatibility and process-tree PSS

Measurements completed 12 December 2026; report finalized 13 December 2026,
India time. **All 18 registered browser fixtures passed their content/action
oracles, and all 18 static escalation decisions matched the declared delivery
mode.** Static extraction losses are retained. This is fixture evidence, not a
general web-compatibility or production-readiness claim.

The full per-fixture comparison is [MATRIX.md](MATRIX.md). Exact snapshots,
scores, process identities and byte measurements are in
[after/results.jsonl](after/results.jsonl); baseline failures remain in
[before/results.jsonl](before/results.jsonl). No push or merge was performed.

## Scope and provenance

- Product/test commit: `7a65e563d37bf8198f3fa680821597b77e5fc931`.
- Source SHA-256: `e45e212817ff1e777761b1ba593a8d351e1951731cfb4da5bd9d9ed07bcc9698`.
- Ground-truth SHA-256: `f91a319611a1dd26a41ebc64d4175ff073dbe365806735ef625dc0fd81faf8b6`.
- The final run started on a clean tree. All 910 tracked files matched the freeze
  manifest after it ended, before archiving output. See `freeze.json` and
  `post-run-verification.json`. WSL Git could not resolve the Windows worktree
  pointer, so the raw source receipt explicitly says revision unavailable;
  Windows Git supplies the verified commit in the freeze manifest.
- The four existing pinned framework fixtures were preserved: React, Vue and
  Angular render on the client; Next renders on the server and hydrates. Seven
  new features each have SSR and CSR variants: same-origin iframe, cross-origin
  iframe, open shadow DOM, forms, spanning/nested tables, delayed content and
  client-side routing. These seven feature pairs are owned HTML/JavaScript
  fixtures, not an exhaustive feature-by-framework cross-product.
- `tests/compatibility/ground_truth.json` and [SPEC.md](SPEC.md) preceded fixture
  execution. Ground truth was not changed to match observed output. Python Turbo
  and Fidelity ran on every fixture. Native Rust received targeted integration
  and shared-vector checks; it did not run a separate 18-fixture metric matrix.
- The same Linux/WSL host, Python environment and delegated-cgroup runner were
  used for baseline and final runs. No dependency upgrade or third-party source
  copying occurred. Isolation, SSRF checks, DNS pinning, quotas and tokenizer
  failures remain enforced. The existing 256-task test setting was reused.

## Changes and failing-first evidence

| Reproduced issue | Before evidence | Final behavior |
| --- | --- | --- |
| Empty Angular `app-root` did not request browser escalation | `matrix-before.xml`; shared Rust vector fails in `rust-before.txt` | Recognize this mount in Python and Rust, retaining the fewer-than-30-visible-words rule; shared corpus now has 23 vectors |
| Same-origin iframe content/actions absent in SSR and CSR | Two failures in `matrix-before.xml` | Traverse accessible same-origin documents, resolve links against their own base URL, observe mutations and reject actions after frame navigation |
| Open-shadow content/actions absent in SSR and CSR | Two failures in `matrix-before.xml` | Traverse open roots and assigned slot nodes; filter hidden/non-content descendants and preserve exact node identities |
| Nested actions not available for identity/visibility checks | Two failures in `nested-before.xml` | Nested activation succeeds, hidden hosts suppress output and actions, mutations reject stale IDs |
| First implementation invoked custom-element constructors while cloning | `boundaries-before.xml`: constructor count increased from 1 to 2 | Build the serialized copy in a separate inert document; snapshot does not invoke page constructors |
| Initial SSR lazy fixture already contained its supposed delayed content | `lazy-fixture-before.txt` | Server renders the catalog/context; the late text/action is inserted after 250 ms; oracle unchanged |
| PSS parser and metric scoring absent | `metrics-before.xml` | Exact `Pss:` parsing, explicit missing/malformed/denied reads, no partial sum or RSS fallback; metrics retain missing/extra/leaked values |

The snapshot walk retains node/depth/output limits and excludes hidden, inert,
aria-hidden and non-content subtrees. Cross-origin or unavailable frames retain
an inaccessible-content notice without child text or actions. Same-origin frame
and shadow roots are observed for changes; operations remain bound to the original
node, owner document and generation. The Python and Rust packaged action runtimes
are byte-identical. The new native regression exercises shadow activation,
mutation invalidation, same-origin extraction and cross-origin exclusion.

The first full suite had 620 passes, seven skips and one failure in the new native
test: its evaluate call supplied statements where the API expects an expression.
The test was corrected to use an expression; no product change was made for it.
Both its failure and the final passing run are retained. Initial lint/type errors
in the new measurement code are also saved. Raw test output is archived unchanged,
including its whitespace; source/spec whitespace checks passed separately.

## Before and after correctness

These are counts over the registered oracle, not estimates. Expected-string
recall is found/expected. The requested must-not-appear precision is reported as
prohibited-string exclusion, not conventional classification precision. Exact
action precision is correct/actual; action recall is correct/expected. A zero
denominator is null/n/a. Each table-cell match checks its declared location,
text and applicable spans, headers or nested-table links.

| Measurement | Static before | Static final | Browser before | Browser final |
| --- | ---: | ---: | ---: | ---: |
| Successful requests | 18/18 | 18/18 | 18/18 | 18/18 |
| Expected strings found | 31/76 | 30/76 | 72/76 | 76/76 |
| String recall | 40.79% | 39.47% | 94.74% | 100% |
| Prohibited strings excluded | 94/94 | 94/94 | 94/94 | 94/94 |
| Correct actions / expected | 15/48 | 14/48 | 42/48 | 48/48 |
| Correct actions / actual (precision) | 15/15 | 14/14 | 42/42 | 48/48 |
| Correct table cells | 12/24 | 12/24 | 24/24 | 24/24 |
| Required/disabled action states | 3/8 | 3/8 | 8/8 | 8/8 |
| Correct escalation decisions | 17/18 | 18/18 | n/a | n/a |
| Descendants after each fixture closes | 0 | 0 | 0 | 0 |

Static CSR misses are measured against the same rendered oracle. They are not
removed from the denominator or counted as browser extraction failures. The
static score falls by one string and action because the SSR lazy fixture was
corrected to insert them only after hydration. That one before/after workload
is different, and its score difference is not a product regression.

Both routing fixtures actually changed URL and content through the returned
action. Tests also filled the required input, selected an option, checked a
checkbox/radio, refused the disabled button and submitted the form. Existing
framework controlled-state/dialog/routing tests remain passing. Tests cover
cross-origin notices and hidden/template/script-only sentinels in the new cases;
the older framework fixtures retain their existing hidden-action sentinel.

The SSR iframe, shadow and delayed-content fixtures correctly return
`needs_fidelity=false` under the requested delivery-mode contract, even though
static extraction misses embedded/shadow/late content. The escalation score
therefore does not establish that auto mode discovers every source of missing
content. [MATRIX.md](MATRIX.md) makes these differences explicit.

## PSS at the busiest observed point

For each fixture, an observer outside the measured tree read
`/proc/<pid>/smaps_rollup` for the Python parent and all recursive browser/runtime
descendants every 100 ms and at stage boundaries. It summed the exact `Pss:`
values, converted KiB to bytes, and retained the largest complete sum, stage,
elapsed time, PID creation identities, per-process values and corresponding RSS.
All final peak samples contained 15 processes, including the parent. The fixture
HTTP servers, Next server and monitoring process were outside that tree.

| Observation | Baseline | Final |
| --- | ---: | ---: |
| Fixtures with a complete busy-tree PSS sample | 18/18 | 18/18 |
| Returned sampling observations | 657 | 693 |
| Incomplete observations / enumeration failures recorded | 63 | 58 |
| Lowest per-fixture peak PSS | 549,257,216 bytes | 550,381,568 bytes |
| Highest per-fixture peak PSS | 668,453,888 bytes | 672,393,216 bytes |
| Final per-fixture peak range in MiB | n/a | 524.885–641.244 |

The final error counters record 42 NoSuchProcess, 20 ProcessLookupError and
20 FileNotFoundError occurrences. Multiple process errors can occur in one
observation. They occurred as processes disappeared or were being reaped; no
permission-denied or malformed-PSS error was recorded. Incomplete observations
were never candidates for a peak. Every retained peak has all enumerated member
reads, and its published total was independently checked against those values.
The parent idle sample and per-stage peaks are retained in each final row.

Summed PSS avoids the shared-page double counting of summed RSS by proportionally
assigning shared resident pages to their mappings. It is **proportional resident
physical memory, not exact exclusive/unique ownership of RAM by this tree**.
Pages shared with processes outside the tree remain apportioned; reads are
sequential and the process list can change between enumeration and reading.
The 100 ms interval can miss shorter peaks. The recorded point is the busiest
complete *observed* sample, not a guaranteed instantaneous maximum.

Baseline and final runs were on the same machine, but the final monitor added
explicit stage-boundary samples and the lazy SSR workload was corrected. The
numbers are published side by side without a memory-improvement or speed claim.
The prior 30-minute memory gate used RSS and a different product commit; these
short compatibility PSS observations do not renew that gate for the changed
snapshot runtime or establish a PSS soak.

## Validation and reproduction

| Check | Observed result |
| --- | --- |
| Initial matrix | 27 passed, 5 failed; retained |
| Initial nested identity checks | 2 failed; retained |
| Focused compatibility/action/vector run | 84 passed |
| Final full Linux Python suite | 622 passed, 7 skipped, zero failures/errors; 1,177.88 seconds |
| Ruff check / format | Passed; 110 files formatted |
| Product / measurement mypy | 23 / 3 source files passed |
| Cargo fmt --check | Passed |
| Cargo clippy --locked --all-targets --all-features -- -D warnings | Passed |
| Cargo test --locked | 21 passed, including shared vectors |
| Native release build | Passed |
| Final fixture executions | 18/18 completed, both engines; all browser oracles pass |
| Post-run freeze verification | 910/910 files match |

The seven skips are five Windows-only tests, the opt-in performance comparison,
and the unit case delegated to Linux namespace integration. Linux namespace,
egress, native and 200-worker tests are in the full run. Test counts overlap;
focused counts must not be added to full-suite counts. Fresh lifecycle/security
receipts are under `current-test-receipts/`; all 664 indexed historical evidence
files were restored or verified byte-for-byte before the measurement freeze.

`verify.sh` records exact check commands. From the repository on the existing WSL
environment, run `/home/kartik/aerobrowse-linux/venv/bin/python -m
benchmarks.compatibility.run run <new-output-directory>` as the observer with
permission to read all sandbox descendants' smaps_rollup. It launches each
measurement through `scripts/run-portable-linux.sh`, which drops the workload to
the normal user and preserves isolation. Existing pinned framework build assets
must be present. Output directories refuse overwrite. The final run used external
`../compatibility-20261212/after`; its source and raw results were copied only
after freeze verification. `summarize.py` documents offline metric aggregation.
`RECEIPTS.json` hashes this archive and links its provenance checks.

Hosted CI, macOS and Windows browser-isolation acceptance were not run. Closed
shadow roots, arbitrary third-party frameworks/sites, cross-origin child access,
all framework-feature combinations and indefinite/concurrent browser memory are
outside these measurements. Native structured-table parity was not assessed by
this Python two-engine matrix. External security review and other engineering
gates remain open. Release recommendation stays **NOT_PRODUCTION_READY**.
