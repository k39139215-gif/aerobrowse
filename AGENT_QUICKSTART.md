# Agent quickstart

Supported browser environment: Linux x86_64, Python 3.11+, installed Chromium,
Bubblewrap, permitted user/network/mount namespaces, and an operator-delegated
cgroup v2 subtree with CPU, memory and PID controllers. Browser operation fails closed
without these. Windows/macOS cannot run Fidelity. See SECURITY.md and the CI
browser job for disposable-runner provisioning; do not disable host policies broadly.

## Install and host configuration

```sh
uv sync --locked --extra dev
uv run playwright install --with-deps chromium
# Debian/Ubuntu: have the operator install bubblewrap.
export AEROBROWSE_CGROUP_ROOT=/sys/fs/cgroup/aerobrowse
export AEROBROWSE_SESSION_TASKS=256
```

On a dedicated disposable Ubuntu 24.04 host, an operator can provision an empty
service subtree once (requires sudo). These commands deliberately alter only the
named test subtree; do not use on a shared production host without operator review:

```sh
sudo apt-get update
sudo apt-get install -y bubblewrap
# Verify existing namespace permission; do not weaken host policy from application code.
unshare --user --map-root-user --net -- python3 -c 'import socket; assert socket.if_nameindex() == [(1, "lo")]'
sudo mkdir -p /sys/fs/cgroup/aerobrowse/driver
sudo sh -c 'echo "+cpu +memory +pids" > /sys/fs/cgroup/cgroup.subtree_control'
sudo sh -c 'echo "+cpu +memory +pids" > /sys/fs/cgroup/aerobrowse/cgroup.subtree_control'
sudo chown -R "$(id -u):$(id -g)" /sys/fs/cgroup/aerobrowse
# Move only this dedicated task shell into the driver leaf before SDK/MCP use.
# This may require host-provisioned cgroup.procs migration permission:
echo $$ | sudo tee /sys/fs/cgroup/aerobrowse/driver/cgroup.procs >/dev/null
```

If namespace creation or controller delegation is denied, stop and have the host
operator configure a dedicated supported environment. Our disposable CI provisions
its own kernel policy explicitly. Set enclosing deployment CPU/memory/PID budgets
for multiple independent SDK instances. Do not import host browser profiles.

## Complete owned tasks

Run from the repository root in that configured environment:

```sh
uv run python -m examples.agent_sdk
uv run python -m examples.agent_mcp
```

Both examples start an ephemeral localhost application with fixture-only credentials,
log in through a real form, update a protected record across explicit tabs, reload,
log out, and assert the server record and expired session. They fail on unmet
assertions. The SDK example explicitly allows 127.0.0.1/32 only for its owned app;
the MCP example launches an actual stdio server with the same operator allowlist.

## Agent tool contract

Discover browser_capabilities first. Navigate with force_js=true for interactive
work and reuse returned session_id. Responses include live tab_id, url, generation
and actions. Choose an action by its accessible name/type, then supply its exact
id and generation. A fill, click, tab switch, reload or new snapshot can replace
the generation; always use the newest map. STALE_ACTION_ID means request a new
snapshot and choose the target again. Never replay a side-effecting click merely
because document navigation interrupted extraction; first inspect the new page.

Tabs: browser_new_tab(url), browser_tabs, browser_switch_tab(tab_id),
browser_close_tab(tab_id), maximum 8. History: browser_back, browser_forward,
browser_reload. Cookies and local storage are ephemeral and shared only among
tabs of the same owned session. No host profile import/export or Authorization
header forwarding. Popups, downloads, service workers and WebSockets remain denied.
Keyboard keys are bounded synthetic DOM events, including Enter form submission;
sites requiring trusted physical input remain unsupported.

`browser_navigate` and `browser_snapshot` accept `compact=true` to return complete
Markdown and controls with one shared generation, plus quality indicators. Compact
responses omit structured tables, document metadata and repeated action fields.
The SDK equivalents are `fetch(url, compact=True)` and `snapshot(compact=True)`.
Full snapshots remain the default.

`browser_pdf(session_id, landscape=false)` returns base64 PDF data and MIME type.
The SDK `pdf()` returns bytes. `browser_evaluate(session_id, expression, timeout_ms)`
evaluates a synchronous JavaScript expression with a 1–5000 ms timeout and a JSON
result capped at 1 MB. The SDK uses `evaluate(expression, timeout_ms=1000)`.
Evaluation invalidates action IDs, so request a fresh snapshot before acting.

`browser_storage` accepts `area` local/session and `action` get/set/remove/clear,
with optional `key` and `value`. It operates on the active page's origin.
`browser_cookies` accepts `action` get/set/clear with optional `name` and `value`,
scoped to cookies applicable to the active URL in the owning browser context.
The SDK has matching `storage()` and `cookies()` methods. These explicitly requested
results can contain credentials. Session closure discards them.

Normal SDK `from aerobrowse import AeroBrowser` and CLI use supervised workers.
The internal aerobrowse.engine.AeroBrowser, FidelityEngine and TurboEngine are
low-level trusted embedding APIs. They are not the documented agent entrypoint.

## Actual LLM evaluation

```sh
export OPENAI_API_KEY=...  # set securely; never put it in committed files
export AEROBROWSE_EVAL_MODEL=... # explicit model ID supported by chat/completions
uv run python -m benchmarks.agent.run
```

This connects the selected model to the actual MCP server and evaluates six
owned tasks. Missing credentials produce NOT_RUN, never a passing result.
See AGENT_EVALUATION.md for measurement scope and latest evidence.

Worker or networked isolated cross-origin frame behavior can fail closed when the
request belongs to a separate Chromium target; this is not broad browser-API parity.
No persistent login import/export. A killed worker loses its ephemeral login state;
create a new session and log in again. Never automatically replay a mutating action
whose navigation interrupted the reply; inspect server/page state first.


## Discovery and capacity recovery

`browser_wait(session_id, name="Save", role="button", timeout_ms=5000)` waits for
an enabled control with that exact accessible name and returns fresh action IDs.
It performs no activation. Existing `action_id`/`generation` waits validate identity
immediately; they cannot follow an old ID to a replacement node. `WAIT_TIMEOUT`
leaves the session usable; `PAGE_NAVIGATED` requires a new snapshot.

With `AEROBROWSE_SESSION_TASKS=256`, the default256-task aggregate pool can reserve
one session. `SESSION_RESOURCE_LIMIT` refuses another before startup; reuse or
close an existing owned session,or let the operator provision a tested larger pool
through trusted embedding. This cannot be changed by MCP tool arguments.
`WORKER_RESOURCE_LIMIT` retires a worker after kernel exhaustion; an exhausted
aggregate pool requires recreation. Never retry by weakening the security quota.

All supported tokenizers ship inside the wheel with checksum-verified vocabularies.
No runtime vocabulary download or cache setup is required. Missing or corrupted
package data returns `TOKENIZER_ERROR`. Local telemetry can be read using the SDK
`metrics_snapshot()`/`metrics_prometheus()` APIs; it contains aggregate bounded
operation labels and sampled memory,not request values or an exact memory peak.


## Remote MCP transport

Local clients should keep using the default bounded stdio transport. For remote
clients, use the authenticated Streamable HTTP transport described in
[REMOTE_MCP.md](docs/REMOTE_MCP.md). HTTP mode requires an operator-managed
`AEROBROWSE_MCP_TOKEN` of at least 32 ASCII bytes. Non-loopback binds additionally
require `AEROBROWSE_MCP_ALLOWED_HOSTS`; strict Host/Origin validation is enabled.
Terminate TLS at a trusted reverse proxy. The single configured token is a shared
operator credential, not per-user identity or a multi-tenant authorization system.
