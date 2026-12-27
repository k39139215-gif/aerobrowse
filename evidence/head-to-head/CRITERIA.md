# Black-box comparison registered 13 December 2026

Measure the content, actions, time and memory cost of each configuration on each
local document. No product edits, parameter tuning or general web claims. After
this commit use only a separate synthetic page to identify the released wire
format. Commit any mapping clarification before touching scored pages.

## Fixed inputs

Use e679595cd3cb5da6fb20114c2ba144f5627f7d52, existing framework builds,
servers and unmodified rendered oracles. SHA-256 digests follow.

- tests/compatibility/ground_truth.json — f91a319611a1dd26a41ebc64d4175ff073dbe365806735ef625dc0fd81faf8b6
- tests/compatibility/held_out.json — 0e59fc393877604b378b114ea86d740ad96b78dfa43a59cacf250300ed2418c3

In file order use react, vue, angular, nextjs and each of same-frame, cross-frame,
shadow, forms, lazy, routing and tables in SSR then CSR. Held out are article-ad,
light-ui and long-report with /sponsor as in the static measurement. Use the
same origins for all sides, with the cross-origin child on another port.
Score initial navigation. Route clicks and form submissions are separate tasks.
Never wait for a matching score or reuse old observations.

## Interfaces

- S and B use a fresh Python SDK process for AeroBrowser in turbo and fidelity
  respectively with 127.0.0.1/32 explicitly allowed, normal tokenizer and the
  existing delegated Linux runner (256 tasks). Return fetch(url) directly.
  No auto escalation or extra ready-selector resnapshot. The first returned
  output can differ from the earlier readiness-assisted matrix.
- D and J use the released Linux x86_64 rendering build of h4ckf0r0day/obscura
  v0.2.9 (Apache-2.0). Use only binaries and public user documentation.
  Run obscura mcp over stdio with --allow-private-network solely to reach owned
  loopback servers, as documented for local tests. No stealth build, stealth
  options, identity, proxy, profile, V8 overrides, tracing or custom scripts.
  D calls browser_navigate with url only. J adds waitUntil=networkidle0, the
  documented dynamic-content wait. Both have JS. Keep the default budgets.
  Collect browser_markdown and browser_interactive_elements after each navigation.
  If needed, supplement missing anchor hrefs from browser_links using only
  unambiguous native matches. No DOM evaluation. Retain raw tool responses.
- Score native Markdown as returned, joining MCP text blocks with newlines and
  removing only transport envelopes. Use the common compatibility scorer's
  whitespace normalization, case-sensitive substrings and prohibited checks
  over all returned content, title, action and table fields. Include any
  supplementary action/link output in exclusion. Exclude protocol IDs, timing,
  source HTML and diagnostics. Never remove page content to improve a score.
- Compare exact multiset (label, href) matches, resolving reported relative
  hrefs against the page, empty href for nonlinks. Keep missing, extra and actual
  counts. Never synthesize labels from the oracle. If the interface lacks an
  action list or an action cannot be decoded, mark that metric unavailable with
  a reason. For tables use reported cell locations, text, spans, inferred headers
  and nesting against every declared field. For Markdown pipe tables keep emitted
  table/row/cell order, trim padding and omit separator rows. Give no credit for
  missing metadata. If there is no structure at all report zero evidenced cells
  on applicable tables and document the limitation. Zero expectations are n/a.
  Errors are never successful empty extractions.

## Procedure and analysis

On one Linux host run three complete sequential rounds. Rotate S B D J left
by (zero-based fixture index + zero-based round index) modulo four. Each cell
gets a fresh process, one cold call and 20 serial warm calls to the same URL in
that process and session. No cache flushing. Cold starts immediately before
launch/exec and ends on receipt of the first full result including initialization,
navigation, extraction and IPC. Warm starts at dispatch and ends at the same
boundary. Score and persist outside timing. No tracing. Publish all samples
and the median of exactly 20 successful warm results. A failed cold result has
no cold latency. Retain warm failures and suppress incomplete medians. Bound
operations at 60 s per result. Stop a cell on transport failure, process exit
or timeout. Record cleanup and abort on unresolved survivors. Keep all attempted
cells, including failures. Never replace a failed product observation with a
retry. Separate harness errors from product results.

An external observer samples parent and recursive children at about 100 ms plus
result boundaries through the last response, excluding servers, observer and
launch wrapper. Use the existing smaps_rollup parser and largest complete PSS
sum, member bytes and birth identities, count at peak and maximum observed
process count including parent. Count incomplete observations separately.
Denied/malformed reads or no complete live sample invalidate PSS. Sampling can
miss transient peaks. PSS apportions shared pages. Record host load, versions,
hashes and clean source provenance. Keep raw results outside checkout until verified.

Publish per fixture and round including cold and warm score variations. Compare
both AeroBrowse modes with both Obscura configurations. Larger matched counts
and more exclusions are better, smaller time, peak PSS and process count are
better. Report each loss even in mixed cases. For resource metrics show three
values and medians. Treat overlapping three-round ranges or a median gap no
larger than the larger within-configuration range as within observed noise,
except exact ties. Missing rounds are inconclusive. This descriptive rule has
no statistical significance guarantee. Differences in returned work and SDK vs
MCP overhead limit attribution. Separate original and held-out quality totals.

## Release record

- [Release](https://github.com/h4ckf0r0day/obscura/releases/tag/v0.2.9), published 2026-12-10T13:15:33Z.
- [Archive](https://github.com/h4ckf0r0day/obscura/releases/download/v0.2.9/obscura-x86_64-linux.tar.gz), 72,493,499 bytes. SHA-256 c96b3997f6a9993b113d3f680d4c0799583dace51bc6329803b34d9ec9c71b25 matches both GitHub release API and [SHA256SUMS](https://github.com/h4ckf0r0day/obscura/releases/download/v0.2.9/SHA256SUMS).
- SHA-256 of obscura is 60854148589163010259b991b2170c56413bb8f8a97420ac429ab6005fe4a2da and obscura-worker is 295f2aed2c2f1d7930fe541cb4ed1af22b82cf479eadca3fdb2b7de504f46e87.
- Tagged [user guide](https://github.com/h4ckf0r0day/obscura/blob/v0.2.9/README.md), [MCP tools](https://github.com/h4ckf0r0day/obscura/blob/v0.2.9/docs/Use-the-MCP-server.md) and [licence](https://github.com/h4ckf0r0day/obscura/blob/v0.2.9/LICENSE).

## Wire mapping confirmed on a separate synthetic document, 13 December

The binary reports obscura 0.2.9. Its stdio handshake accepts 2024-11-05.
Use the quoted accessible name from each ref line. For anchor controls only,
request browser_links and match its JSON lines by exact text to one distinct
destination. Retain this extra output for exclusion even when the link is
absent from the controls. The explicit no-elements response means zero actions.
Default Markdown and control limits are 4,000 characters and 100 controls.
The Markdown probe emitted pipe rows without a separator or span fields.
Record only the cell fields it supplies. The four configurations use the same
pre-exec launch barrier under the regular account, after cgroup preparation.
The 60-second deadline covers the entire request, including all MCP reads.
