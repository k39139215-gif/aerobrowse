# Security model

This branch is a remediation candidate, not a production certification.
Track open gates in AUDIT.md and ENGINEERING_REPORT.md.

## URL and transport policy

Only HTTP(S) destinations are allowed. Credentials in URLs, control characters,
backslashes, scoped IPv6, private/non-public addresses and internal hostname
suffixes are rejected. IDNs are normalized with strict IDNA rules. All DNS answers
must be public unless explicitly allowlisted by the application. Mixed public and
private answers fail closed. Redirect targets are revalidated with a count limit.
Python shares one deadline between DNS slot admission and resolution.
Python tries validated numeric addresses in DNS order within each family,
IPv4 first. Only TCP setup can fall back, within one connect deadline. TLS
handshakes and requests are never replayed. Rust pins reqwest's
resolver to validated socket addresses. TLS retains hostname/certificate checks.
Neither uses environment proxies. Ordinary HTTP retrieval strips sensitive
request headers and cookies and removes response cookies. The Chromium broker
uses a separate browser-scoped cookie path for ephemeral form authentication;
Explicit session Authorization is scoped to an exact origin. See the session details below.

Python and Rust support explicit development allowlists configured by the
operator. The defaults allow no private networks. An MCP caller cannot set the
allowlist. IPv4 and IPv6 link-local addresses, including the metadata endpoint
at 169.254.169.254, remain blocked even when a configured CIDR includes them.
IPv4-mapped and transition IPv6 paths are conservatively rejected. DNS checks
alone are not the security boundary: actual socket destinations are pinned.

## MCP tool access

Python and native MCP omit `browser_evaluate`, `browser_cookies`,
`browser_session_state` and `browser_authorization` from discovery and dispatch
unless the operator sets `AEROBROWSE_ENABLE_SENSITIVE_TOOLS=1` at startup. Grant
access only to trusted clients. A tool request cannot change this setting.
Other operations can still expose private page data, including origin storage,
screenshots and downloads. The SDK and direct native session are embedding APIs
and do not use this MCP flag.

## Browser boundary and platform capabilities

Linux Fidelity uses Bubblewrap user, network, mount, PID, IPC and UTS namespaces.
The network namespace has no usable external interface; no broker socket or proxy
port is exposed to the browser. The trusted host Playwright controller fulfills
intercepted HTTP(S) requests through SafeTransport, which pins validated numeric
socket addresses. Routing is a compatibility/mediation layer, not the final egress
boundary. Removing it still leaves the browser without host network access.
The browser receives only its exact installed distribution, read-only system
libraries/fonts/certificates, private tmpfs home/tmp/run, a private proc view and
minimal devices. Environment credentials and host home contents are not mounted.
Windows/macOS Fidelity return NETWORK_ISOLATION_UNAVAILABLE. There is no weaker
network fallback. Turbo remains available with the same public-destination policy.

Service-worker scripts and network requests use the same broker policy as page
HTTP requests. Native service workers pause before execution while interception is
installed, with at most 64 attached page/worker targets.

Python brokers WebSockets only for the live default execution context of the
main frame in the owning Chromium CDP session. Chromium's frame ID, security
origin and context identity must agree. The broker denies child frames, workers,
opaque origins and missing identity. It retires channels on document replacement
and directs replies to the original unique execution context. An unrelated
iframe navigation leaves the main document's channels intact. Connections use
validated pinned sockets, TLS verification, same-origin requests and at most one
negotiated subprotocol. Redirects are rejected.

Native CDP events allow up to 96 MiB to carry the escaped and base64 copies of
a 16 MiB multipart body. The native input frame cap remains 8 MiB. There are at
most eight sockets per session, 256 KiB per message, 8 MiB total per direction, four queued outgoing
messages and a five-minute lifetime. Navigation and page/session close cancel
sockets. Native same-origin document WebSockets use a Rust host relay over CDP
bindings with pinned destinations, system certificate roots, exact origin checks
and an authenticated binding payload. Chromium checks CSP through a native
socket probe cancelled inside the network namespace. Native iframe sockets and
dedicated/shared Worker networking remain denied. Native subprotocol offers allow
up to 16 distinct tokens and verify the selected token.
Popups are closed and disk downloads are
not accepted. Explicit same-origin downloads return bounded inline bytes. Python supports controlled
ephemeral form/cookie authentication
through the browser-scoped pinned broker. Host Chrome profile mounting and HTTP authentication challenges are unsupported.
Explicit portable state is capped at 2 MiB and includes current-origin storage
and applicable host-only, unpartitioned cookies (including HttpOnly secrets).
Callers must protect exported state. Import requires an active matching origin;
it replaces storage and merges cookies without retaining expiry. No host paths
are accepted for uploads or downloads; inline file bytes are capped at 2 MiB.
Explicit document-bound transfer handles stage files up to 16 MiB in 256 KiB
chunks, with a 60-second idle expiry and explicit cancellation. Same-origin range
downloads can stream up to 1 GiB when the server provides strong ETags and exact
byte ranges. Each response is capped at one chunk and validated before it is returned. Upload chunks
require contiguous offsets and fixed-size chunks, except the final remainder.
Browser HTTP response/request bodies are capped at 16/17 MiB respectively. The
broker buffers a complete bounded body. Chunking does not enable direct browser
sockets or host filesystem access. Chromium
currently starts with Playwright's no-sandbox default inside the outer namespace/mount boundary. This
is an explicit limitation: network namespaces alone are neither a filesystem
sandbox nor a complete Chromium sandbox. The additional mount restrictions do
not establish protection against kernel/browser exploits. Runtime library mounts
are trusted system data and may include platform-wide configuration. Do not place
secrets in browser distribution or system runtime paths.

## Workers and kernel quotas

MCP sessions own killable child processes with correlated, bounded JSON IPC,
serialized actions, startup/request/lifetime deadlines, idle reaping and teardown.
Linux requires an operator-delegated cgroup v2 root in AEROBROWSE_CGROUP_ROOT for
Fidelity worker operations. Missing kernel controls return
RESOURCE_ISOLATION_UNAVAILABLE; only Turbo/snapshot remains available. Workers
enter the quota before browser startup. Delegation requires the controller process
inside the delegated hierarchy as well as correct subtree ownership. There is no
runtime sudo or automated permission change. Use disposable CI workers to test
setup; scripts/ci-in-quota.sh is CI-only provisioning, not a deployment installer.

Windows process workers use nested kill-on-close Job Objects for memory, CPU and
process caps; that does not enable Windows Fidelity. Defaults: 1 GiB/session,
4 GiB/pool, 64 processes/session, 256/pool, 100% one core/session and 200%/pool,
15-second worker startup, 1800-second session lifetime, 300-second idle lifetime,
45-second request deadline, a maximum of 8 sessions (subject to aggregate
budget reservation) and 16 outstanding calls per session. Python
ResourceLimits and SessionManager configure these limits. Separate browser versus
renderer process counts are not enforced; aggregate PID limits include threads
on Linux. Pools are per server instance; operators must cap multiple instances
with an enclosing deployment quota. CPU caps bound consumption, not wall latency. The default Linux 64-task/session
budget is intentionally conservative and can reject Chromium startup because
Linux counts threads too; supervised-browser acceptance/soak explicitly configures
256/session while retaining the 256 aggregate ceiling. This is not equivalent
to supporting eight concurrent browsers. Low budgets fail with WORKER_RESOURCE_LIMIT
and retire the session; choose and benchmark explicit deployment quotas.

Hard termination precedes slot release. Cleanup failures retain capacity accounting.
Linux uses cgroup.kill plus process-group termination and a guardian for parent-death
cleanup; Windows closes Job handles. Tests and evidence must verify each OS path.
The public synchronous AeroBrowser SDK and CLI own killable process workers and
kernel resource pools, with request deadlines and session lifetime bounds. Internal
engine classes remain trusted embedding APIs without supervision. Independent SDK
instances have independent resource pools; deployment must cap their aggregate. The host controller,
Python worker, operator and cgroup delegation are trusted. The mount sandbox covers
Chromium descendants, not the host-side Python process or its dependency supply chain.

## Browser actions

Action IDs encode a random snapshot generation, retain exact node identities in
an isolated CDP execution world, and are never resolved by ordinal or selector.
Snapshot HTML and actions are captured in one renderer task. MutationObserver
records, including mutation/restoration, invalidate the generation. Validation
checks document, URL, identity, visibility, disabled state and fingerprint immediately
before DOM activation in the same task; focus handlers are revalidated. These are
synthetic DOM events, not trusted physical pointer/keyboard input. Sites requiring
isTrusted are unsupported. Bounded key DOM events are synthetic; Enter on text inputs explicitly submits the
owning validated form unless its key handler prevents default. Other keys do not
promise physical default behavior. No click target substitution occurs on stale state.

A site's own event handler may intentionally navigate, submit or change state.
Atomic target identity does not prove the business meaning of arbitrary JavaScript.
Page content and screenshots remain sensitive, untrusted outputs. No prompt-injection
immunity, secret classifier or external security certification is claimed.

## MCP transport and ownership

The supported CLI transport is UTF-8 newline stdio, limited to 8 MiB per input frame
before SDK JSON decoding, depth 32, 8192 nodes, 2048 entries/container and 2796204
characters/string (tool schemas retain narrower limits); JSON integer literals are capped at 128 digits regardless of
Python's interpreter-wide integer conversion setting. Partial frames have a 10-second total deadline, 64 requests
may be active and duplicate active request IDs terminate the connection. Replies
have an 8 MiB serialized cap and 10-second output-write deadline. SDKs still own
negotiation, cancellation and request/tool schemas. Unsupported batches are rejected.
See docs/ENGINE_PARITY.md for the full contract and in-process API limitations.

Stdio is local-process trust, not remote authentication. Transport-owner checks
and random session IDs isolate clients; one process-wide SDK session is not an
HTTP multi-tenant service. Logs omit URLs, submitted values, headers, cookies and
raw tracebacks. The Python worker returns a correlated `BROWSER_OPERATION_FAILED`
reply for an otherwise unhandled Playwright error. Worker stderr is discarded.
Network diagnostics omit URL credentials, queries and fragments. Request paths,
page console messages, screenshots and extracted content can contain sensitive
website data. Treat these outputs as untrusted and keep them out of public logs.

## Reporting

Report reproducible issues privately to k39139215@gmail.com, including revision,
platform, minimal reproduction and impact. Do not include credentials or customer
data. No response-time SLA is guaranteed. Older 0.2.0 deployments do not inherit
these branch changes merely by sharing a version number.

The packaged MCP command accepts the operator-only environment variable
`AEROBROWSE_SESSION_TASKS` as a canonical integer from 1 through 256. It changes
only the per-session task budget; aggregate CPU/memory/task ceilings stay at their
defaults. Invalid values fail at startup with `INVALID_RUNTIME_CONFIG`. Omitting
it retains 64. For the tested Chromium configuration, explicitly set it to 256;
this does not imply multiple concurrent browsers fit the aggregate pool. Tool
arguments cannot change this setting, and it never enables private-network access.

## Stateful browsing continuation

The public AeroBrowser SDK and CLI now use bounded supervised process workers,
with the same kernel quota requirement for browser actions as MCP. Internal engine
classes remain low-level trusted embedding APIs. In-memory Chromium cookies are
forwarded only from intercepted browser-selected request headers through the pinned
one-hop broker. Ordinary HTTP continues stripping Cookie/Authorization/Set-Cookie.
Chromium applies Set-Cookie domain/path/Secure/HttpOnly/SameSite/expiry policy;
there is no host-side cookie jar. Explicit `browser_authorization` values are held
in the host broker for one exact HTTP(S) origin per session. Scheme, host and port
must match after destination validation, including each redirect and subresource.
Setting another origin replaces the old value. Clearing and session retirement
remove the configuration. Arbitrary intercepted Authorization and
Proxy-Authorization headers remain stripped. HTTP authentication challenges remain
unsupported.
Tabs share the owned context; other sessions have independent ephemeral storage.
Explicit tabs are bounded at 8 and popups remain denied. IDs never execute across
snapshot/tab/document generations. Operator development allowlists are explicit.

Redirect note: Playwright route() resumes redirect hops without callbacks in the
pinned build. Supported pages now use direct CDP Fetch interception per request,
including every redirect hop. Chromium computes scoped cookies, and the host
broker pins/validates each destination and enforces bounds. Direct TCP/UDP remains
blocked at the namespace boundary even after the CDP sessions are detached.
Browser error documents cannot be reported as successful snapshots.

Page CDP Fetch interception does not claim support for every auxiliary Chromium
target. Requests from separate worker/OOPIF targets that are not brokered remain
blocked by OS networking. Keep isolation enabled even if a site requires an
unsupported target. Context-created tabs are the supported page targets.

## Developer continuation controls

Static Rust extraction filters hidden and template ancestors and hidden descendant
label text. It omits credentials, query strings and fragments from extracted link
targets. These filters cannot determine all CSS or script-driven visibility.
Native live browsing requires the isolated Linux runtime described above.
Synthetic keyboard editing checks exact target identity again after cancellable
beforeinput; page-induced replacement never receives the value. Discovery waits
return fresh generations and do not execute discovered controls.

Session admission reserves configured task/memory budgets against the aggregate
pool. `SESSION_RESOURCE_LIMIT` rejects a request before browser startup.
Workers check session and aggregate PID and OOM counters before replying.
Resource exhaustion retires the worker. Operator metrics use bounded labels,
omit request inputs and are available only through local embedding APIs.

## Streamlit playground

The demo admits six fetch attempts per session and 30 per server process in a
rolling 60-second window. Failed attempts count. The limiter retains timestamps
only and runs before browser creation. Restarting a process clears its window.
For public multi-process deployments, enforce a shared quota at the gateway.
