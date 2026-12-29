# AeroBrowse — browser automation for AI agents with MCP and Python

AeroBrowse is an open-source browser automation toolkit for AI agents. It combines
bounded HTTP retrieval (Turbo), isolated Linux Chromium browsing (Fidelity),
structured page snapshots, and session-scoped actions through Python and the
Model Context Protocol (MCP). It also includes a native Rust HTTP/CDP implementation;
the MCP command uses the Python runtime.

This hardening branch is **not production-ready**: read
[AUDIT.md](AUDIT.md) and [ENGINEERING_REPORT.md](ENGINEERING_REPORT.md) for verified
results and open acceptance gates. These documents describe this checkout, not a
released package or every capability on `main`.

## Choose a browsing mode

| Mode | Use it for | Behavior and limits |
|---|---|---|
| Turbo | Static HTML, documentation, articles and server-rendered pages | HTTP retrieval and semantic extraction; reported static actions are not executable |
| Fidelity | JavaScript pages, forms and controlled interactive workflows | Chromium with an isolated Linux runtime; requires namespaces and delegated cgroup v2 controls |
| Auto | Workflows that may need JavaScript rendering | Starts with HTTP and escalates on application-shell indicators; never bypasses network policy |

## Documentation

- [Quickstart](AGENT_QUICKSTART.md): Python SDK, stdio MCP and complete owned tasks.
- [Frequently asked questions](docs/FAQ.md): platform support, action IDs, authentication and token measurements.
- [Security model](SECURITY.md): network restrictions, isolation and operational requirements.
- [Engine capabilities](docs/ENGINE_PARITY.md): Python and native Rust support by operation.
- [Benchmarks](BENCHMARKS.md) and [agent evaluation](AGENT_EVALUATION.md): reproducible measurements and evidence limits.
- [Acceptance criteria](ACCEPTANCE.md), [audit](AUDIT.md) and [engineering report](ENGINEERING_REPORT.md): remaining release gates.
- [Contributing](CONTRIBUTING.md) and [changelog](CHANGELOG.md).

The repository is the documentation home. [llms.txt](llms.txt) is a concise index
for tools that choose to consume it; [llms-full.txt](llms-full.txt) is generated
from the README, FAQ and engine contract. Neither file guarantees AI indexing,
recommendations or citations.

## Installation

Python 3.11 or newer is required. From this checkout:

```sh
python -m pip install -e ".[dev]"
python -m playwright install --with-deps chromium
```

For reproducible development, install uv and run `uv sync --locked --extra dev`.
`uv.lock` records exact Python dependency resolutions. Native Rust:

```sh
cargo build --locked --release --manifest-path rust_core/Cargo.toml
```

For plain Markdown, pass one or more URLs to the release binary.

```sh
rust_core/target/release/aerobrowse markdown -j 16 https://example.org/ https://example.com/
```

The command fetches up to four URLs concurrently by default (`-j` / `--concurrency` accepts `1..=32`) through one bounded client
pool. It checks each destination and redirect against the Turbo network policy,
including `AEROBROWSE_ALLOW_NETWORKS`. Successful documents go to stdout in input
order with a Markdown horizontal rule between them. A page that requires
JavaScript reports `FIDELITY_REQUIRED`. If any URL fails, the command keeps
the successful documents and exits with status 1. Batch errors and optional
`--tokens` counts go to stderr with one-based input indexes.

### Verified Rust CLI Benchmarks (Static Markdown Extraction)

These WSL Ubuntu runs left no surviving processes or cgroups. Blood Browser and
Obscura can execute JavaScript. AeroBrowse's `markdown` command performs bounded
static extraction. A Fidelity referral ends the attempt without rendering the page.

#### 10,000 Real Public HTTPS URLs (107 Hosts, 3-Way Host-Paced)

Each engine received the same 9,896 URLs across 107 hosts. Host restrictions
withheld 104 URLs per engine after HTTP 403 responses. CLI time sums each
engine's 200 launches, excluding host pacing and the other engines. The full
run took 7 h 53 min including those intervals and verification. PSS medians
pool samples per engine across 475,880
samples in total. Peaks are sampled maxima. A qualifying output passed the
content filters but may still be incomplete.

| Metric | AeroBrowse (`aa5a4d5`) | Blood Browser `0.1.1` | Obscura `main` (`508d54e`) |
|---|---:|---:|---:|
| CLI wall time | **1,219.80 s** (20.3 min) | 7,465.12 s (124.4 min) | 8,234.59 s (137.2 min) |
| Pages/sec | **8.1128** | 1.3256 | 1.2018 |
| Qualifying outputs/sec | **7.7463** | 1.2834 | 1.1141 |
| Median PSS | **17.68 MiB** | 1,414.06 MiB | 661.71 MiB |
| Peak PSS | **73.49 MiB** | 2,792.18 MiB | 4,130.34 MiB |
| Qualifying outputs | 9,449 (`95.48%`) | **9,581** (`96.82%`) | 9,174 (`92.70%`) |
| Nav shortcut leakage (8,614 matched) | **0.65%** | 24.36% | 36.50% |
| Hidden-text matches (1,144 eligible) | 513 (44.84%) | 503 (43.97%) | 1,144 (100.00%) |
| OOM kills | **0** | 0 | 4 |

The navigation check counts standalone skip or jump lines on the 8,614 pages
where all three engines qualified. The hidden-text check looks for six-word
matches from explicitly hidden HTML on 1,144 of those pages across 23 hosts.
Both are indicators. Live responses and visibility can differ between visits.

**PR #25 follow-up.** Only the 444 AeroBrowse errors were retried with
`d200bdd` (0.3.0). Bounded gzip/Brotli decoding and a narrower IP classification
addressed two categories covering 415 errors (93.47%). All 126 unsupported
encodings and 225 of 289 blocked destinations qualified. The other 64 blocked
destinations returned `FIDELITY_REQUIRED`. Recoveries also included 15/15
network errors, 8/8 timeouts and 1/2 HTTP errors. In total, 375 qualified
on the first attempt and five hard errors remained. The follow-up took 139.11 s
of CLI time, with 10.47 MiB median PSS, 68.54 MiB peak PSS and zero OOM kills.
The original three-way results above exclude this follow-up.

#### 1,000 Real Public HTTPS URLs (44 Hosts, Host-Paced)

After a Blood timeout the scheduler withheld one corresponding AeroBrowse URL.
Time sums each engine's launches. Median PSS is the median of launch medians.

| Metric | AeroBrowse (`44fe609`) | Blood Browser `0.1.1` |
|---|---:|---:|
| Nonempty outputs / submitted | 975 / 999 | 986 / 1,000 |
| CLI wall time | **351.76 s** | 860.11 s |
| Output pages/sec | **2.772** | 1.146 |
| Median PSS | **11.49 MiB** | 218.81 MiB |
| Peak PSS | **25.79 MiB** | 754.88 MiB |
| Content marker matches | 950 | 952 |
| Standalone nav shortcuts | **0** | 213 |
| JS heap-limit warnings | **0** | 29 |
| Connection failures / timeouts | **0 / 0** (23 policy blocks) | 13 / 1 |

#### 933-Page Local Mixed Corpus & 1-CPU / 512 MiB Check

At `76a8c66` the stock CLI ran four requests in flight. The serial measurement
used a separate driver linked to the same library. Each row summarizes three
cold launches. Wall time is the median. PSS shows the median and maximum of
the three sampled process-tree peaks. The constrained rows use the same
100-page subset at default concurrency.

| Mode | Wall Time | Pages/s | PSS (median / peak) |
|---|---:|---:|---:|
| AeroBrowse default (`4` in flight) | **0.190 s** | **4,917.85** | **11.40 / 11.79 MiB** |
| AeroBrowse serial driver (`1` in flight) | **0.289 s** | **3,228.35** | **9.58 / 10.46 MiB** |
| Blood Browser `0.1.1` default (`4`) | 0.404 s | 2,308.21 | 32.72 / 33.60 MiB |
| Blood Browser `0.1.1` `-j 1` | 1.132 s | 823.94 | 19.57 / 20.01 MiB |
| 100 pages, `1 CPU / 512 MiB` AeroBrowse | **0.029 s** | **3,502.06** | **10.38 / 10.46 MiB** |
| 100 pages, `1 CPU / 512 MiB` Blood `0.1.1` | 0.099 s | 1,011.18 | 26.98 / 27.07 MiB |

#### 3-Way Local Timing and Local + Public Smoke Checks

Cold medians pool seven launches each on the invoice, Unicode and table
fixtures. Hidden-marker hits count individual checks on nonempty outputs
across all four local fixtures and five public sites. Each engine ran 43 times.
AeroBrowse referred all ten JS-dependent attempts to Fidelity.

| Engine | Binary Size | Pooled Static Cold (21 runs) | Hidden-marker hits / checks |
|---|---:|---:|---:|
| **AeroBrowse (`76a8c66`)** | **26.46 MB** | **7.01 ms** | **0 / 23** |
| Blood Browser `0.1.1` | 26.86 MB | 11.27 ms | 0 / 43 |
| Obscura `main` (`508d54e`) | 128.09 MB (`240.53 MB` w/ worker) | 38.19 ms | 23 / 43 |

Turbo works on supported Python platforms. Fidelity requires Linux with Bubblewrap and permission to create user/network/mount
namespaces. Fidelity through either public SDK or MCP additionally requires delegated cgroup v2 memory/CPU/PID
controllers configured through `AEROBROWSE_CGROUP_ROOT`. Windows/macOS Fidelity returns
`NETWORK_ISOLATION_UNAVAILABLE`. Do not bypass this restriction. Chromium is
launched with no network interfaces and host-brokered, validated HTTP requests.
The public synchronous SDK, CLI and MCP runtime own supervised process workers.
The Rust Turbo engine also exposes a persistent newline-delimited JSON session.
After building, run the executable at rust_core/target/release/aerobrowse with
the turbo-session command and send one JSON request containing a URL per line.
It returns one JSON result per line. Repeated requests in that process reuse a
bounded HTTP client pool after fresh DNS resolution and destination validation
for each request. The Python SDK continues to construct its Python TurboEngine
by default.
Low-level engine classes remain trusted internal embedding APIs. See [SECURITY.md](SECURITY.md).
The CI browser job provisions namespace permissions on its disposable Ubuntu
runner; production hosts must provision their own restricted execution environment.

## Screenshot checks

Use a new PNG filename for each capture. Both CLIs support `fetch`. The standalone
Rust CLI also supports a single `markdown` URL with a screenshot (without `--tokens`).

```sh
aerobrowse fetch https://example.org --screenshot desktop.png --viewport 1280x800
aerobrowse markdown https://example.org --screenshot mobile.png --viewport 390x844 --full-page
```

```python
from aerobrowse import AeroBrowser

with AeroBrowser() as browser:
    result = browser.fetch("https://example.org", screenshot="initial.png", viewport=(800, 600))
    if result["success"]:
        png = browser.screenshot("full.png", full_page=True)
    else:
        print(result["error"]["code"])
```

Capture selects isolated Chromium directly. Ordinary Rust Markdown stays on Turbo.
Use the Linux isolation setup above and point `AEROBROWSE_CHROMIUM` at the Chromium
executable for native capture. Missing isolation fails closed with
`NETWORK_ISOLATION_UNAVAILABLE` or `RESOURCE_ISOLATION_UNAVAILABLE`. The CLI
closes the browser. The SDK keeps it open for visual checks until context exit.
Calling `screenshot()` after a static fetch loads the tracked URL again in Fidelity.
Use `fetch(..., screenshot=...)` for a single navigation. Wait for specific UI
content before taking a later screenshot if rendering is asynchronous.

### Batch screenshots with the Python CLI or SDK

Run one isolated Chromium process for a sequence of URLs on Linux with delegated quotas.
Each URL uses a fresh browser context, page and network broker. Cookies, local storage,
and session storage start empty even for repeated visits to the same origin.

```sh
python -m aerobrowse.cli fetch --screenshot-dir shots --viewport 1280x720 https://example.org/ https://example.com/
```

```python
from aerobrowse import AeroBrowser

report = AeroBrowser.screenshot_batch(
    ["https://example.org/", "https://example.com/"], "captures", viewport=(1280, 720)
)
```

The batch saves only PNGs, numbered `0001.png`, `0002.png` in input order.
Use `--full-page` or `full_page=True` for bounded full-page captures.
The report separates worker and browser startup (`boot_ms`) from each page's
`elapsed_ms`, including context creation, navigation, paint settling, context
cleanup and the file write. The first failure stops the batch and closes the worker.
Existing files and earlier successful captures are preserved. Use a new output
directory for another run. The standalone Rust CLI retains its single-URL capture interface.


A viewport is 1–4096 CSS pixels per axis and persists on the tab. Full-page capture
is limited to 16,384 pixels per axis and 16,777,216 pixels total. Existing response
limits still apply. Screenshots can contain private data. Existing files are never
overwritten. A write failure returns `SCREENSHOT_WRITE_FAILED`.

## Python API

```python
from aerobrowse import AeroBrowser

with AeroBrowser(default_mode="auto") as browser:
    page = browser.fetch("https://example.com")
    if not page["success"]:
        print(page["error"]["code"])
    else:
        print(page["markdown"])
        print(page["original_tokens"], page["extracted_tokens"], page["tokenizer"])
```

See [AGENT_QUICKSTART.md](AGENT_QUICKSTART.md) for complete SDK/MCP task examples
and [AGENT_EVALUATION.md](AGENT_EVALUATION.md) for actual-model evaluation.

Modes: `turbo` does not automatically escalate; `fidelity` requires Chromium; `auto` escalates
sparse application roots and explicit JavaScript requirements. A network-policy
error never triggers fallback. These are heuristics, not framework compatibility
guarantees. Static action candidates have `executable: false`.

Static snapshots include `static_incomplete_reasons`, also in compact output.
Only `javascript_notice` and `javascript_shell` set `needs_fidelity`. The other
codes are advisory. An `iframe` can contain a separate document, a
`custom_element` can host a shadow tree and a `declarative_shadow` template
can declare one. A page can contain any of these and still supply the text
you need. An empty list cannot rule out delayed or script-inserted content.

On initial Fidelity navigation, Python and native Rust allow up to 400 ms from
the start of the first DOM scan for pending same-origin HTTP(S) frames, `aria-busy` regions,
or empty main, section, article and landmark regions on scripted pages. Up to 32
targets share one deadline. Pages without those signals return immediately.
The browser takes a fresh snapshot when the targets settle or time runs out.
For content that arrives later, use `wait(name=..., role=...)` or `snapshot()`.
Static extraction and explicit snapshots do not perform this wait.

`fetch(url, force_fidelity=False)`, `snapshot()`, `click(action_id, generation)`,
`fill(action_id, text, generation)`, `select(action_id, value, generation)`,
`perform("check", action_id, bool, generation)`,
`perform("press", action_id, key, generation)`, `scroll(x=0, y=600)`,
`wait(action_id, generation, timeout_ms=5000)`, `screenshot()`, and `close()`
are implemented in Python. Screenshots return bounded PNG bytes and can contain
sensitive page content. Numeric IDs and arbitrary CSS selectors are not executable.

When an action follows a Turbo fetch, AeroBrowse navigates Fidelity to the tracked
URL, re-extracts the live DOM, and returns `STALE_ACTION_ID` with `synchronized:
true` and a new action map. Select the intended action from that response and
retry using its `id` and `generation`. No action is performed during that handoff.
Every new snapshot invalidates earlier IDs. DOM changes also invalidate IDs.

Snapshots contain title, markdown, actions, table cell/header metadata, extraction
quality indicators and token/character measurements. `reduction_pct` now aliases
**token** reduction, not the old character metric. `character_reduction_pct` is
separate. Default tokenizer: `tiktoken/cl100k_base`; alternative encodings:
`SemanticPruner(tokenizer="o200k_base")` or `p50k_base`. Metrics record library
version. Tokenizer failure is an explicit `TOKENIZER_ERROR`, never an estimate.
No fixed token saving, RAM footprint or latency is promised.

Python and Rust Turbo preserve the request query when fetching a URL. They
omit credentials, queries and fragments from extracted link targets in Markdown
and static action metadata. For example, `/report?quarter=2#revenue` becomes
`/report` on the same origin. A copied link may therefore open a different view.
Use a live Fidelity action when the original link target matters.

## MCP setup and sessions

```json
{
  "mcpServers": {
    "aerobrowse": {"command": "python", "args": ["-m", "aerobrowse.mcp_server"]}
  }
}
```

Use the Python interpreter from the installed environment. Stdio stdout contains
protocol messages only. The official FastMCP implementation handles protocol
initialization, JSON-RPC, validation and cancellation.

`browser_navigate(url, force_js=false, session_id=null)` creates an owned session
when no ID is supplied. Reuse its returned session ID in subsequent calls. IDs
are bound to the MCP transport session, not just possession of a string. Browser
state is never shared between owners. A dedicated worker serializes each
session's operations and preserves Playwright thread affinity.

**Sensitive MCP tools are off by default.** To enable the four tools marked
below, set `AEROBROWSE_ENABLE_SENSITIVE_TOOLS=1` in the Python or native MCP
server environment before startup. Restart the server after changing it.
Only grant this to trusted clients. JavaScript evaluation can act as the signed-in
user, and exported state may include credentials. The SDK is unchanged.

| Tool | Required arguments beyond session_id |
|---|---|
| browser_navigate | url; optional force_js, compact, max_tokens |
| browser_snapshot | optional compact, max_tokens, cursor, since |
| browser_find_text | query, optional case_sensitive and max_results (1–20). Searches the last capture without refreshing IDs or consuming its cursor. |
| browser_click | action_id, generation |
| browser_fill | action_id, generation, value |
| browser_select | action_id, generation, value |
| browser_check | action_id, generation, checked |
| browser_press | action_id, generation, key |
| browser_scroll | optional x, y |
| browser_wait | action_id/generation or exact name; optional role, timeout_ms |
| browser_screenshot | none |
| browser_pdf | optional landscape |
| browser_evaluate (opt-in) | expression; optional timeout_ms |
| browser_storage | optional area, action, key, value |
| browser_cookies (opt-in) | optional action, name, value |
| browser_authorization (opt-in) | origin and optional value; omit value to clear |
| browser_session_state (opt-in) | optional action (export or import) and state for import |
| browser_network_requests / browser_console_messages | optional limit, 1–100 |
| browser_capabilities | none; no session required |
| browser_tabs | none |
| browser_new_tab | url |
| browser_switch_tab / browser_close_tab | tab_id |
| browser_back / browser_forward / browser_reload | none |
| browser_close | none |

Tool responses use `success`, structured `error.code`/`error.message` on failure,
and page snapshots on successful actions. Request operations include request and
session IDs. Do not assume HTTP success from a returned dictionary: inspect
`success`. Session defaults: configured maximum8 (subject to aggregate budget reservation),300-second idle lifetime,
45-second request timeout. Idle cleanup runs every 10 seconds. Each session admits at most 16 outstanding calls. Cancellation
retires the session and queues cleanup. Retiring resources still count against
capacity; incomplete cleanup returns CLEANUP_PENDING. Owned process workers are
forcibly retired on timeout, cancellation or crash; a replacement session loses
its ephemeral browser login. See AGENT_QUICKSTART.md for recovery.

Navigation and snapshots accept `compact=true` for complete Markdown and a compact
action map using the top-level generation. Full responses remain the default.

The supervised Python SDK and Python MCP also support `max_tokens` (512–32,768)
instead of compact mode. Continue with `snapshot(max_tokens=1024, cursor=page["next_cursor"])`
while the cursor is nonempty. To read changes after an action, pass the most
recent budgeted `snapshot_id` as `since` with a budget. Each chunk contains
untrusted page data. See [reading and comparing snapshots](AGENT_QUICKSTART.md#reading-and-comparing-snapshots)
for how to reconstruct text and actions, what counts toward the budget and
when to refresh live IDs. Native Rust MCP does not support this option.

PDF export returns base64 data. Evaluation accepts synchronous expressions returning
JSON, with a maximum five-second execution timeout and a 1 MB result limit.
Storage supports get/set/remove/clear for current-origin local/session storage.
Cookies support get/set/clear for the active URL within the owned browser context.
`browser_authorization` configures one HTTP Authorization value for an exact
HTTP(S) origin in the owned session. Set it after navigation, then navigate or
reload. Setting another origin replaces the previous configuration. Omitting
`value` clears the named origin. Credentials stay in the host broker and apply
only to requests matching the configured scheme, host and port.
`browser_network_requests` and `browser_console_messages` return bounded diagnostics
for the active Fidelity tab. Buffers hold at most 256 entries per type and omit
credentials, query strings and fragments from request URLs. Console text is page
content and may include sensitive information.
See [the page-tool API examples](AGENT_QUICKSTART.md#agent-tool-contract).

## Configuration and network restrictions

Private networks are denied by default. The Python SDK accepts a policy in
code. Operators can set `AEROBROWSE_ALLOW_NETWORKS` for Python MCP and Rust Turbo or
`AEROBROWSE_NATIVE_ALLOW_NETWORKS` for native Chromium. Link-local addresses
remain blocked even when a configured range includes them.

```python
from aerobrowse.security import NetworkPolicy, Limits
from aerobrowse import AeroBrowser

# Local development only; scope to the smallest required address range.
policy = NetworkPolicy(allow_networks=("127.0.0.1/32",),
                       limits=Limits(timeout=10, response_bytes=2 * 1024 * 1024))
browser = AeroBrowser(policy=policy)
```

The default Python policy caps URLs at 8,192 characters, Turbo bodies at
4 MiB, browser request and response bodies at 17 and 16 MiB respectively,
and redirects at five. It limits parsing to 100,000 nodes and 128 levels.
The network deadline is 20 seconds (12 for a standalone `TurboEngine`).
All DNS answers must pass policy. Connections use validated numeric addresses
and verify TLS against the hostname. Environment proxies are ignored.
Ordinary HTTP retrieval strips credentials. The Chromium broker preserves
browser-selected cookies and applies explicitly configured Authorization only
to its exact origin. HTTP authentication challenges remain unsupported.

Python Turbo bounds both compressed and decoded sizes for gzip and deflate.
Rust Turbo does the same for gzip and Brotli. Both honor recognized HTTP
charsets, give a byte-order mark precedence and fall back to UTF-8 for unknown
labels. Page extraction returns `UNSUPPORTED_CONTENT_TYPE` for declared
non-text media outside the supported document types, PDF signatures at the
start of the decoded body or embedded NULs. A missing type alone is allowed.
Explicit file downloads are separate from page extraction.

Resource blocking is opt-in: `FidelityEngine(block_heavy_resources=True)`.

## Native Rust scope

Native Turbo validates resolved IPs and pins reqwest destinations. It provides
real `tiktoken-rs/0.12.1:cl100k_base` measurements and static, non-executable
action candidates. The native Linux CDP session implements isolated Chromium
navigation, live DOM actions, tabs, history, waits and screenshots. This does not
establish complete Python parity or Windows/macOS live-browser support. See the
[operation-level contract](docs/ENGINE_PARITY.md). `aerobrowse mcp` requires the
installed Python SDK and launches its maintained MCP server.

To select the existing native Rust MCP runtime explicitly from the Python CLI:

```bash
python -m aerobrowse.cli mcp --engine native --native-binary /absolute/path/to/aerobrowse
```

The installed `aerobrowse mcp --engine native` command accepts the same options.
You can also set `AEROBROWSE_NATIVE_BINARY` to the Rust executable. This replaces
the launcher process with `native-mcp`, preserving stdio, signals and exit status;
it does not import the Python browser stack or fall back to it on failure.
The native runtime requires Linux, `AEROBROWSE_CHROMIUM`, delegated
`AEROBROWSE_CGROUP_ROOT`, and its own optional `AEROBROWSE_NATIVE_ALLOW_NETWORKS`
operator configuration. It serves one session per connection and always uses
Chromium. The default Python engine continues to support its existing session
and Turbo behavior. See the [runtime contract](docs/ENGINE_PARITY.md).

## Known limitations and troubleshooting

- Ephemeral form/cookie sessions, explicit tabs and history are tested on owned
  fixtures for Python and native Linux. Portable state and inline files are described
  below. Linux service workers use the pinned host broker on Python and native
  Rust. Python supports bounded same-origin WebSockets from a verified top-level
  Chromium document with zero or one negotiated subprotocol. Python denies
  iframe and worker sockets. Native Rust supports bounded same-origin document
  ws/wss over a pinned host relay and CDP binding, with up to 16 offered protocols.
  Native iframe and Worker sockets remain denied.
  Host Chrome profiles, HTTP authentication challenges,
  popups, disk downloads and trusted physical input remain unsupported.
- Linux CI verifies namespace operation and basic handoff/live actions/staleness.
  Exhaustive iframe egress and crash-recovery coverage remain open.
- Native extraction is less complete than Python for tables and ARIA metadata.
- Static extraction cannot establish computed CSS visibility or information recall.
- Active pages and screenshots may themselves contain confidential information.
  Form values are omitted, but arbitrary page prose is not a DLP boundary.
- `BLOCKED_DESTINATION`: check the URL/policy; use narrow explicit allowlists only
  for trusted development services.
- `STALE_ACTION_ID`: request a new snapshot and choose the action again.
- `NETWORK_ISOLATION_UNAVAILABLE`: use a Linux host that permits user/network
  namespaces. No unsafe launch switch is provided.
- `TOKENIZER_ERROR`: reinstall a complete package and verify bundled vocabulary
  data; supported encodings initialize offline and never download at runtime.

## Verification

```sh
python -m pytest
python -m ruff check aerobrowse tests
python -m ruff format --check aerobrowse tests
python -m mypy aerobrowse --ignore-missing-imports --check-untyped-defs
cargo fmt --manifest-path rust_core/Cargo.toml --check
cargo clippy --manifest-path rust_core/Cargo.toml --all-targets --all-features -- -D warnings
cargo test --locked --manifest-path rust_core/Cargo.toml
cargo build --locked --release --manifest-path rust_core/Cargo.toml
```

Linux browser tests are marked `browser`; deterministic fixtures are used rather
than third-party sites. See [BENCHMARKS.md](BENCHMARKS.md), [SECURITY.md](SECURITY.md)
and [CHANGELOG.md](CHANGELOG.md). MIT license.

## Phase-two runtime contract

[PHASE2_AUDIT.md](PHASE2_AUDIT.md) tracks release blockers.
[COMPATIBILITY.md](COMPATIBILITY.md) describes real pinned framework fixtures and
synthetic DOM action semantics. [docs/ENGINE_PARITY.md](docs/ENGINE_PARITY.md)
selects Python as authoritative browser runtime; native Rust HTTP has a narrower
contract and Rust MCP integrates Python. [SECURITY_REVIEW_PACKAGE.md](SECURITY_REVIEW_PACKAGE.md)
contains external assessment preparation, trust assumptions and reproduction.

The supported MCP CLI uses bounded UTF-8 newline stdio before SDK parsing.
Remote HTTP/SSE is not exposed. Local process trust is required; there is no remote
client authentication. Worker controls and default quotas are in SECURITY.md.
Do not expose trusted in-process FastMCP/SDK APIs as an unbounded multi-tenant service.
Atomic browser activation targets an exact retained DOM node using synthetic DOM
events; flows that require trusted physical user input are unsupported.

For the tested Linux MCP Chromium configuration, the operator can explicitly set
`AEROBROWSE_SESSION_TASKS=256` alongside the delegated `AEROBROWSE_CGROUP_ROOT`.
The default remains 64 tasks per session; the aggregate ceiling remains 256.
Invalid task budgets fail startup. This is a resource setting, not permission to
reach private networks; see SECURITY.md for deployment limits.

## Stateful agent operations

Authenticated cookie sessions work through Chromium-scoped cookies and the pinned
broker. Cookies/storage are ephemeral per owned context; tabs share that context.
Use `new_tab(url)`, `tabs()`, `switch_tab(tab_id)`, `close_tab(tab_id)`, `back()`,
`forward()`, `reload()` and `capabilities()` on the public SDK; MCP has corresponding
browser_ tools. Maximum8 explicit tabs; page-created popups remain denied.
After Fidelity activation, navigation remains in that context to preserve auth.
`serialized_output` measures canonical JSON including action metadata, separately
from Markdown-only extracted_tokens. Recalculate full MCP framing cost in clients.

Operator-only `AEROBROWSE_ALLOW_NETWORKS` is an optional comma-separated strict
CIDR allowlist for MCP development fixtures. Empty by default. Never enable broad
private networks for production; this is not an untrusted tool argument.

## Dynamic controls and operator metrics

`browser.wait(name="Save", role="button", timeout_ms=5000)` waits for an enabled,
visible control by exact accessible name and optional role. The MCP equivalent is
`browser_wait(session_id=..., name="Save", role="button", timeout_ms=5000)`.
It returns fresh action IDs in `wait.matched_action_ids`; it executes nothing.
Multiple matches are returned explicitly. Existing ID/generation waits validate
identity immediately; a missing discovery target returns `WAIT_TIMEOUT`, while a
changed document returns `PAGE_NAVIGATED`. No stale ID is remapped.

The public SDK and trusted `SessionManager` expose `metrics_snapshot()` and
`metrics_prometheus()` for operator-controlled collection. Request logs include
request/session IDs, a bounded operation label, engine, duration and outcome;
URLs, form values and credentials are omitted. Metrics aggregate navigation/action
success, fallbacks, extraction failures, crashes, timeouts, latency histograms,
active sessions and sampled worker-tree RSS. Snapshots and Prometheus output also
include per-operation request/failure counts and latency histograms, including
network request and console diagnostics calls. These local methods are intentionally
not MCP tools or an unauthenticated HTTP endpoint. Memory samples include shared
mappings and exclude processes that exited before sampling; they are not exact
peak memory. See BENCHMARKS.md for the shared aggregate-pool workload harness.

Session admission reserves each configured per-session task and memory budget from
the aggregate pool. `SESSION_RESOURCE_LIMIT` means another session cannot be
reserved even if `max_sessions` is higher. For example, a256-task session inside
a256-task pool permits one owned session. Trusted embedding can explicitly choose
`ResourceLimits(processes=256, global_processes=512)` for two sessions after
capacity testing; this does not alter packaged MCP defaults. Kernel exhaustion
returns `WORKER_RESOURCE_LIMIT` and retires the affected worker. Pools with an
observed aggregate exhaustion event require recreation; limits are never relaxed.

Synthetic keyboard editing supports Backspace/Delete, Home/End, Left/Right,
Control+A/Meta+A, single printable Unicode characters and textarea Enter.
Cancellable keydown/beforeinput events are honored; target replacement during
preparation is rejected. Trusted hardware events, clipboard, modifier shortcuts,
Tab default focus movement and full contenteditable editing remain unsupported.

Supported Python tokenizers ship checksum-verified compressed vocabularies in the
package. Worker tokenization requires no first-run download, shared temp cache,
or network connection. Missing/corrupted data returns `TOKENIZER_ERROR`.

## Portable state and bounded files

Python SDK/worker and both Linux MCP servers expose `session_state`, `upload`
and `download` (MCP names have a `browser_` prefix).

- `session_state()` exports versioned JSON for the current origin: localStorage,
  sessionStorage and at most 100 host-only, unpartitioned cookies applicable to the
  current URL, including HttpOnly values. The entire state is capped at 2 MiB
  measured as compact UTF-8 JSON.
  Save that sensitive JSON yourself; the browser does not write it to disk.
- Navigate a fresh session to the same origin, then call
  `session_state("import", state)` and reload. Import replaces both storage areas
  and merges supplied cookies. Cookie expiry is not preserved: imported cookies
  are session cookies. It does not import IndexedDB, domain cookies, partitioned
  cookies, cache, passwords, extensions or broker Authorization. It is not an
  unrestricted Chrome profile backup. Failed imports restore prior storage and
  touched cookies. If rollback fails or the document changes during import,
  the browser closes and returns `STATE_ROLLBACK_FAILED`.
- `upload(action_id, "report.csv", base64_data, mime_type="text/csv")` assigns one
  inline file to a fresh file-input action, using synthetic DOM input/change
  events. Decoded bytes are capped at 2 MiB; no host path is accepted. Submit
  with a separate action. Refresh IDs after upload as with other mutations.
- `download(url)` fetches a URL on the active page's origin through Chromium and
  the normal validating broker. It returns `{data, size, mime_type}` with base64
  data capped at 2 MiB. Existing broker response limits also apply before this
  result cap. Disk downloads remain denied. CORS, redirects and ordinary browser
  cookie rules apply; blob/data/file URLs are not supported.

Real fixture regressions: [MCP](tests/test_portable_mcp.py) and
[SDK with worker](tests/browser/test_portable_sdk.py). These features require the
same Linux namespace, mount and cgroup controls as other browser operations.

For larger files, `transfer` (`browser_transfer` over MCP) stages one file per
active document, up to 16 MiB, in 256 KiB chunks. Begin an upload with
`transfer("upload_begin", name="report.csv", size=byte_count)`, then send each
chunk as base64 with `transfer("upload_chunk", transfer_id=handle, offset=offset,
data=chunk)`. Use full 256 KiB chunks followed by the final remainder. Retrying
the most recent identical chunk returns the current offset. Finish with
`transfer("upload_finish", transfer_id=handle, action_id=current_file_input_id,
generation=current_generation)` and submit using the returned snapshot.

For a regular download, call `transfer("download_begin", url=same_origin_url)`, then
`transfer("download_chunk", transfer_id=handle, offset=offset)` until `done` is
true. This buffers at most 16 MiB. For larger downloads, use
`transfer("download_stream_begin", url=same_origin_url)`. It requires strong ETags
and exact byte-range support, validates every 256 KiB range with `If-Range`, and
supports resources up to 1 GiB while retaining at most the current chunk. Redirects
are rejected in this streaming mode. The server must expose `ETag` and
`Content-Range` to browser JavaScript. Uploads remain staged and capped at 16 MiB.
Each result contains base64 `data` and the next `offset`. Reads support
retries at the same byte offset. Call `transfer("cancel", transfer_id=handle)`
after reading or abandoning a transfer. Cancellation is idempotent. Handles
expire after 60 idle seconds and belong to their session, tab and document.
Navigation discards staged data. A successful upload consumes its handle.

Chunking bounds SDK/worker/MCP messages. The broker and renderer buffer staged
files within the 16 MiB cap. Range downloads cache a single 256 KiB chunk.
Browser HTTP responses allow 16 MiB and request bodies allow 17 MiB, including
multipart overhead. Turbo request/response limits remain
4 MiB. Session-state JSON retains its 2 MiB cap. Transfer data uses memory and
accepts no host filesystem path.

The MCP input frame cap is 8 MiB. A 2 MiB file occupies 2,796,204 base64
characters before JSON framing. The file cap leaves room for request metadata,
worker messages, and MCP responses containing both text and structured data.
