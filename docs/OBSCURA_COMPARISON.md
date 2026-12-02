# AeroBrowse and Obscura: evidence-based comparison

This is a source and repository comparison, not a product ranking. Public
metadata and source links were checked on **2 December 2026**. Obscura was not
run, and no speed, memory, safety or compatibility winner is claimed. Recheck
time-sensitive facts before relying on them.

## Project snapshot

| Project | Public snapshot | What it establishes |
|---|---|---|
| [Obscura](https://github.com/h4ckf0r0day/obscura) | 38,630 stars, 3,106 forks, v0.2.8, Apache-2.0; inspected source commit [`428c1fe`](https://github.com/h4ckf0r0day/obscura/commit/428c1fe0e6b45d8f6fe4978e4edf46866feea8d5) | Public adoption, a published release and ongoing source activity; not proof of quality |
| [AeroBrowse](https://github.com/k39139215-gif/aerobrowse) | 1 star, 1 fork, package version 0.2.0, MIT; `main` at [`e08344e`](https://github.com/k39139215-gif/aerobrowse/commit/e08344e0e22f006f1368bbb61f93d7886044a6cb) | An early project with a smaller user base; not a product-quality verdict |

Obscura's latest published release is [v0.2.8](https://github.com/h4ckf0r0day/obscura/releases/tag/v0.2.8),
published 30 November 2026. Its current source continues to move beyond that
release. AeroBrowse's `main` contains PR #1's first hardening phase. PR #2's
follow-up is merged into `fix/production-hardening` at
[`44fd2c3`](https://github.com/k39139215-gif/aerobrowse/commit/44fd2c39d1f5987594bf8b4727c52aab34fba04e),
which has fresh engineering checks in progress and has not been merged into
`main`. The implementation report identifies commit `0450352` as the fully
verified source revision. The package metadata still says 0.2.0, so neither
repository branch should be treated as the published package artifact.

## Capabilities

| Area | Obscura | AeroBrowse on `main` | Current reading |
|---|---|---|---|
| Browser core | Rust/V8 native rendering, with render and no-render builds | On `main`: Python Playwright/Chromium and separate Rust HTTP/CDP paths. On the hardening branch: isolated Chromium on supported Linux deployments | Obscura has the broader native rendering architecture. AeroBrowse's hardening browser path requires documented Linux kernel controls and fails closed where unsupported. |
| MCP | Stdio and optional HTTP; snapshots, Markdown, references, interaction, waits, JavaScript evaluation, storage, tabs, diagnostics, screenshots and PDF | On `main`: the 0.2.0 MCP surface. The hardening branch adds FastMCP stdio sessions, bounded work queues, cancellation and cleanup | Obscura documents more transports and browser features. The two AeroBrowse source revisions must not be conflated. |
| Extraction | Native Markdown, links, structured extraction and accessible references | On `main`: semantic pruning and static actions. The hardening branch adds bounded extraction for selected headings, lists, tables, forms, landmarks and embedded-content notices | Compare recall and omissions on identical fixtures before drawing quality conclusions. |
| Action identity | Snapshot references with page-preserving interaction support | On `main`: numeric action IDs without generation scope. The hardening branch uses live DOM node handles with document, generation and mutation checks | The hardening implementation returns explicit stale-action errors; cross-project workload testing is still needed. |
| Network boundary | Public source includes an SSRF crate and destination validation | On `main`: released HTTP path lacks a production SSRF boundary. The hardening branch adds pinned public-only HTTP and a Linux Chromium namespace/broker; unsupported hosts fail closed | Both publish network controls in source. This comparison is not an independent security assessment. |
| Distribution | Published v0.2.8 archives for Linux, macOS and Windows, including rendering variants | Python package metadata remains at 0.2.0; hardening-source Rust and isolated browser support have platform-specific limits | Obscura has the simpler native-binary onboarding path. Check AeroBrowse's platform requirements before deployment. |
| License | Apache-2.0 | MIT | Apply the license policy of your project. |

## Evidence and limits

Sources: [Obscura MCP documentation](https://github.com/h4ckf0r0day/obscura/blob/2a79d28c6cca58949a96f54c859be32d075ee3e2/docs/Use-the-MCP-server.md),
[Obscura Markdown extraction](https://github.com/h4ckf0r0day/obscura/blob/2a79d28c6cca58949a96f54c859be32d075ee3e2/docs/Markdown-extraction.md),
[Obscura network client](https://github.com/h4ckf0r0day/obscura/blob/2a79d28c6cca58949a96f54c859be32d075ee3e2/crates/obscura-net/src/client.rs),
[Obscura release](https://github.com/h4ckf0r0day/obscura/releases/tag/v0.2.8),
[AeroBrowse README](../README.md), [AeroBrowse security model](../SECURITY.md),
[AeroBrowse audit](https://github.com/k39139215-gif/aerobrowse/blob/fix/production-hardening/AUDIT.md),
and [AeroBrowse engineering report](https://github.com/k39139215-gif/aerobrowse/blob/fix/production-hardening/ENGINEERING_REPORT.md).

The engineering report records passing Python, Rust, browser-fixture and
runtime checks for its identified source revisions. It also identifies open
gates: independent security review, incomplete native platform parity and
unsupported browser capabilities. A passing test suite does not establish
production readiness.

## What would make a fair performance comparison

Run both implementations against the same controlled pages. Record exact
source and package versions, fixture hashes, OS, CPU, memory, browser build,
commands and warm-up policy. Measure cold and warm startup, navigation and
action success, extracted token counts, content recall, peak process-tree RSS
and crash recovery. Publish raw results and failures. No same-machine run has
been performed for this note.
