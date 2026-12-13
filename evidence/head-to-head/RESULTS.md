# Direct navigation on 21 local pages · 13 December 2026

[Every fixture, round, loss and noise classification](MATRIX.md) · [Protocol](CRITERIA.md) · [Raw responses](results.jsonl.gz) · [Audit](audit.json)

The four configurations completed 5,292 of 5,292 requests across 252 fresh
processes. Each fixture has three cold and 60 warm responses per mode. The
browser missed both 250 ms delayed updates on all 126 attempts. The earlier
[compatibility run](../compatibility/RESULTS.md) waited for readiness and took
another snapshot. This comparison scored the first response to each navigation.

## Observed costs

These medians summarize 63 cells per mode. Each warm value entering the median
covers 20 serial calls. See the matrix for the three actual rounds per fixture.

| Mode | Cold ms | Warm ms | Peak tree PSS MiB | Maximum processes, median |
| --- | ---: | ---: | ---: | ---: |
| AeroBrowse Turbo | 930.305 | 9.738 | 61.176 | 1 |
| AeroBrowse Fidelity | 3098.186 | 119.690 | 575.871 | 15 |
| Obscura default | 84.624 | 42.392 | 37.724 | 1 |
| Obscura networkidle0 | 580.431 | 540.546 | 38.152 | 1 |

Per-fixture wins / losses / within noise / ties for AeroBrowse, with each row
covering 21 comparisons per metric. The registered range rule is descriptive.

| Pair | Cold | Warm | Peak PSS | Processes |
| --- | --- | --- | --- | --- |
| Turbo vs default | 0/16/5/0 | 18/0/3/0 | 1/20/0/0 | 0/0/0/21 |
| Turbo vs networkidle0 | 1/10/10/0 | 21/0/0/0 | 1/20/0/0 | 0/0/0/21 |
| Fidelity vs default | 0/20/1/0 | 0/16/5/0 | 0/21/0/0 | 0/21/0/0 |
| Fidelity vs networkidle0 | 0/19/2/0 | 21/0/0/0 | 0/21/0/0 | 0/21/0/0 |

## Quality across all cold and warm responses

The 18 original fixtures have 4,788 required strings, 5,922 exclusion checks,
3,024 expected actions and 1,512 structured cell checks across repetitions.

| Mode | Required found | Excluded | Correct / returned actions | Cells matched |
| --- | ---: | ---: | ---: | ---: |
| Turbo | 1890 | 5922 | 882/882 | 756 |
| Fidelity | 4660 | 5922 | 2896/2896 | 1512 |
| Default | 4279 | 3025 | 2394/2520 | 0 |
| networkidle0 | 4410 | 3024 | 2520/2646 | 0 |

**Table sensitivity.** Obscura emitted pipe rows with blank lines. The registered
adapter separated them and matched 0/12 per document. Joining those rows after
the run matched 5/12 on every applicable response in each mode (630/1,512).
Both scores depend on the adapter. Missing span, nesting and header metadata
receives no inferred credit. Zero matches does not imply zero readable text.

Turbo missed client-rendered content, embedded and shadow content, and both
late updates. Fidelity lost the late text and action to networkidle0 in each
response. It also missed the same-origin SSR child text and action twice in 63
attempts. Obscura missed same-origin and shadow actions and returned prohibited
hidden strings. One default React response lacked all five expected strings.

On the three held-out pages every mode found 630/630 strings and 63/63 actions
with no extra actions. Exclusions were 189/189 Turbo, 135/189 Fidelity and
126/189 in each Obscura configuration. Fidelity included visible same-origin
sponsor text in 54/63 article responses. This fails the unchanged static oracle
but the frame itself was accessible and visible. Both Obscura modes returned
the hidden survey draft 63 times. No held-out cells were defined.

## Scope and reproduction

The frozen [976-file checkout](freeze.json) at f2274a1 retained the product
and fixtures from e679595. [Verification](post-run.json) preceded archiving.
The [release record](release.json) and upstream SHA256SUMS identify the Apache-2.0
Obscura v0.2.9 Linux x86_64 archive and its digest. Only the released binary and
documentation were used. No tracing or stealth options were enabled.

The Python worker used aerobrowse.engine.AeroBrowser directly. The public
supervised SDK and its additional worker cost were outside this measurement.
Obscura used several MCP calls per result. The Python checkout was on /mnt/c
and the binary on Linux storage. Interface work, cache state, filesystem and
host load limit attribution. All 17,576 PSS samples were complete. No survivor
was observed among 1,134 sampled identities. Sampling can miss short peaks and
children. The 1-minute host load ranged from 0.3125 to 1.8408.

From the repository root, replay without either browser using
`python -m benchmarks.head_to_head.report evidence/head-to-head/results.jsonl.gz ../replay.md`.
Compare the new file with MATRIX.md. To repeat the experiment on the same WSL
setup, use the frozen revision, build the pinned local fixtures, freeze to a new
external directory and run `python -m benchmarks.head_to_head.runner /path/to/obscura ../new-run/matrix`
with the Linux venv as observer. The existing wrapper drops workload privileges.
Copy audit.py and verify.py to that external directory and run from the checkout
using Linux and Windows Python respectively, before archiving. The audit includes
an immediate local process check. Run validation on a disposable checkout because
existing integration tests regenerate legacy receipts. The archived validate.sh
requires a fresh external output directory as argument two for each job.

Local validation passed 647 Python tests with seven skips and 22 Rust tests.
Ruff checks and formatting, both mypy scopes, Cargo formatting and locked
all-target/all-feature Clippy with warnings denied passed. Initial failures and
fresh lifecycle receipts are included. Hosted CI and macOS were not exercised.
