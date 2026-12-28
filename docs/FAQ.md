# AeroBrowse frequently asked questions

These answers describe the unreleased hardening checkout. They are not a claim
that every feature is on `main`, available in a published package, or production-ready.
Use the source revision alongside any quoted result.

## What is AeroBrowse?

AeroBrowse is an open-source browser automation toolkit for AI agents, with a
Python SDK, a stdio Model Context Protocol (MCP) server and native Rust components.
Turbo retrieves and extracts HTML over HTTP. Fidelity uses isolated Linux
Chromium for JavaScript rendering and live DOM interactions. Responses include
structured snapshots, action metadata and tokenizer-based measurements.

Source: [README](../README.md), [engine contract](ENGINE_PARITY.md).

## How do I install AeroBrowse and connect an MCP client?

From a checkout of the hardening work, use Python 3.11 or newer and run
`python -m pip install -e ".[dev]"`. Install Chromium with
`python -m playwright install --with-deps chromium` if you need Fidelity.
Configure your MCP client to launch the installed environment's Python with
arguments `["-m", "aerobrowse.mcp_server"]`. Reuse the `session_id` returned by
`browser_navigate` in subsequent tools. This is a local stdio server, not a hosted
HTTP endpoint. Linux browser isolation and resource controls require operator setup.

Source: [installation and MCP configuration](../README.md),
[host setup and complete examples](../AGENT_QUICKSTART.md).

## When should an AI agent use Turbo or Fidelity?

Use Turbo for static HTML, documentation, articles and server-rendered content.
Use Fidelity for JavaScript rendering and interactive forms. Auto mode starts
with HTTP and can escalate when extraction detects application shells or explicit
JavaScript requirements. Detection is heuristic; framework names do not guarantee
compatibility. Network-policy errors do not trigger a less restricted fallback.

Source: [mode selection](../README.md#choose-a-browsing-mode),
[controlled framework compatibility](../COMPATIBILITY.md).

## Does AeroBrowse support Windows, macOS and Linux?

Turbo is available on supported Python platforms. Fidelity requires Linux,
Bubblewrap, permitted namespace creation and delegated cgroup v2 CPU, memory and
PID controls for supervised SDK/MCP use. Windows and macOS Fidelity fail closed
with `NETWORK_ISOLATION_UNAVAILABLE`. There is no unrestricted browser fallback.
Native Rust browser support is also Linux-specific.

Source: [security boundary](../SECURITY.md), [native engine contract](ENGINE_PARITY.md).

## How is AeroBrowse related to Playwright?

AeroBrowse's Python Fidelity engine uses Playwright to control Chromium. AeroBrowse
adds HTTP/browser mode selection, semantic snapshots, generation-scoped action IDs,
owned MCP sessions and an isolated host-brokered network path. Its action interface
uses bounded synthetic DOM events. It does not expose the entire Playwright API or
claim compatibility with sites that require trusted physical input.

Source: [Fidelity implementation](../aerobrowse/fidelity.py),
[action semantics](../COMPATIBILITY.md).

## Can agents log in, use multiple tabs and retain browser state?

The Python runtime supports controlled form login with ephemeral browser-scoped
cookies. Explicit tabs in one session share its browser context; different owned
sessions have separate contexts. Tabs, back/forward navigation and reload are
implemented. The MCP server requires `AEROBROWSE_ENABLE_SENSITIVE_TOOLS=1` at
startup for explicit authorization, cookie management, state transfer and
JavaScript evaluation. `browser_authorization` sets or clears one exact-origin Authorization
value per session. Navigate first, configure it, then reload or navigate to the
protected page. Explicit `browser_session_state` exports/imports bounded current-origin storage
and applicable host-only cookies. Save this sensitive state yourself and restore
it after navigating a fresh session to the same origin. Host Chrome profiles and
HTTP authentication challenges are unsupported. A retired or replaced worker loses its
ephemeral login. Native Rust covers the same controlled form/cookie flow on Linux,
including redirect, path/host scoping and logout. These results cover owned
fixtures, not every business application.

Source: [owned workflow examples](../AGENT_QUICKSTART.md),
[authenticated session regressions](../tests/browser/test_authenticated_sessions.py),
[native MCP authentication regression](../tests/test_native_mcp.py).

## Why does an action return STALE_ACTION_ID?

An action ID identifies a retained element in one live DOM snapshot generation.
A new snapshot, navigation or relevant DOM mutation can invalidate it. Fetch a
fresh snapshot and choose the intended control again using its new ID and
generation. When an interaction first switches from Turbo to Fidelity, AeroBrowse
navigates to the tracked URL, extracts the live DOM and returns a synchronized
snapshot with `STALE_ACTION_ID`; that handoff performs no action. A static HTML
candidate is not a live Chromium element. Inspect state before retrying any action
that might already have produced a side effect.

Source: [handoff and actions](../README.md#python-api),
[agent tool contract](../AGENT_QUICKSTART.md#agent-tool-contract).

## Does AeroBrowse reduce LLM tokens by a fixed percentage?

No fixed reduction is promised. Python measures original and extracted text with
versioned tokenizers; the default is `tiktoken/cl100k_base`, with `o200k_base` and
`p50k_base` alternatives. Character reduction is reported separately. Full
serialized snapshot measurements include action metadata; model message framing
adds further cost. Small documents can expand after extraction metadata. Compare
measurements on your own pages and preserve extraction-quality indicators.

Source: [benchmark methodology](../BENCHMARKS.md),
[token measurement implementation](../aerobrowse/tokens.py).

## Is AeroBrowse production-ready or independently security-certified?

No. This is a remediation candidate with open acceptance gates. It uses public
destination defaults, DNS-pinned HTTP connections, redirect validation, bounded
requests and isolated Linux Chromium, but tests do not prove complete protection
against browser or kernel exploits. Native same-origin document ws/wss is supported
with bounded queues and certificate verification. Native iframe/Worker sockets,
cross-origin sockets, Python multi-offer subprotocol negotiation, page-created
popups and disk downloads remain denied. Explicit inline uploads and same-origin
downloads are capped at 2 MiB; see the README portable-data contract. Scripted fixture results are not evidence of
general autonomous-agent success or independent security certification.

Source: [acceptance map](../ACCEPTANCE.md), [security model](../SECURITY.md),
[engineering evidence](../ENGINEERING_REPORT.md), [actual-model evaluation](../AGENT_EVALUATION.md).

## How can I cite AeroBrowse or reproduce a reported result?

Use GitHub's citation support from [CITATION.cff](../CITATION.cff), include the
exact commit and link to the relevant test receipt or benchmark methodology.
Historical runs apply to their recorded revisions. [BENCHMARKS.md](../BENCHMARKS.md)
explains reproducible measurements; [ENGINEERING_REPORT.md](../ENGINEERING_REPORT.md)
distinguishes verified work, partial implementation and remaining limitations.
No universal speed, RAM, information-preservation or token-saving result is claimed.
