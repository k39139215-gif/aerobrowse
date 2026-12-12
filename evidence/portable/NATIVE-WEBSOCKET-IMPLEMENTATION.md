# Native document WebSockets

Verified on 10 December 2026 in the local Linux environment. This report supersedes the denial-only native WebSocket description in NATIVE-WEBSOCKET-BOUNDARY.md. That older report remains evidence of its earlier implementation.

## Current behavior

Native Linux document ws/wss now uses tokio-tungstenite on the host. Chromium stays inside its private network namespace. A CDP binding carries bounded connect/send/close messages, and Runtime.evaluate delivers bounded responses to the originating execution context. Both native-session and native-mcp process browser activity while the client is idle. Waiting for activity can be cancelled without interrupting CDP writes.

The host obtains the initiating origin and frame from CDP, validates exact scheme/host/port after mapping ws to http and wss to https, resolves and validates every address, and connects to the validated addresses directly. Redirect handshakes are rejected. Cookie headers come from Chromium for the exact target URL, excluding partitioned cookies. Explicit Authorization remains scoped to the exact origin. HTTP and WSS use system certificate roots through Rustls.

An injected adapter invokes Chromium's native WebSocket constructor to check document CSP and mixed-content rules, then immediately cancels the probe inside the network namespace. Cancelling the probe prevents Chromium's failed-connection backoff from delaying repeated successful relay connections. A listener installed before page scripts records enforced connect-src violations. A private binding token and captured browser functions prevent the tested direct binding and Object.prototype.toJSON spoofing cases.

The relay allows eight connections including pending handshakes, 256 KiB per message, four queued outbound messages, 8 MiB per direction and a five-minute lifetime. It accepts up to 16 distinct offered subprotocol tokens and verifies the server selection. Capacity rejection sends a close response directly. Navigation, execution-context destruction, tab close and session close cancel sockets. Close during a pending cookie lookup cancels that pending handshake.

## Verification

The receipts overlap and their counts must not be added.

| Receipt | Result | Coverage |
| --- | --- | --- |
| native-websocket-integration-final.xml | 70 passed, zero failures/errors/skips, 477.14 seconds | Native navigation/authentication/isolation, MCP, protocol, state rollback, chunked transfers, range downloads, service workers and Python/native sockets before the last CSP listener, capacity, pending-close and prototype-tampering adjustments |
| native-websocket-final.xml | 26 passed, zero failures/errors/skips, 140.85 seconds | Latest native socket tests, Python/native service-worker and socket MCP tests, portable state and native protocol/cancellation/EOF cleanup |

The latest socket cases verify text/binary/Blob echo, Cookie/Authorization/Origin headers, multiple offered subprotocols, trusted WSS, untrusted certificates, hostname mismatch, server-declined protocols, redirect rejection, oversized outgoing messages, 24 sequential connections, idle server push with an acknowledgement, 24 simultaneous requests producing eight opens and 16 closes, iframe rejection and navigation cleanup. The CSP test also tries to suppress later policy events, mutate Set.prototype.add, expose private policy state and forge a binding payload.

Rust unit tests pass 18/18. Strict Clippy, rustfmt, focused Ruff checks and Git whitespace checks pass. The native capabilities regression checks the advertised 16 MiB staged-file limit across pipelined responses.

Reproduce the latest integration receipt from Windows using the existing WSL runtime and delegated resource quotas.

```powershell
wsl.exe -d Ubuntu -u root --exec /bin/bash /mnt/c/Users/kartik/.codex/worktrees/obscura-page-diagnostics/aero-speed/scripts/run-portable-linux.sh tests/test_native_websocket.py tests/test_worker_networking.py tests/test_native_protocol.py --maxfail=1 --junitxml=evidence/portable/native-websocket-final.xml
```

## Compatibility still open

Native iframe and Worker sockets and all cross-origin sockets remain unavailable. The adapter provides bounded document messaging. Full native WebSocket API compatibility, close-code/reason propagation, extension negotiation, high-volume backpressure semantics and complete browser conformance remain open. A CSP denial conservatively rejects all socket probes pending in that document during the same check. The five-minute lifetime and per-direction aggregate limits are implementation bounds, with unit and focused integration coverage rather than a complete five-minute soak or every aggregate-limit combination.

Windows/macOS still need browser confinement and launch integration. Hosted CI has been configured to include these tests and has not run on these local uncommitted changes. Public-site browsing was not rerun after the native socket implementation.

## Versions and guidance

The locked native dependencies include tokio-tungstenite 0.28.0, tungstenite 0.28.0, reqwest 0.12.28 and rustls-native-certs 0.8.5. The implementation uses their installed source APIs and locked release builds.

Modern Web Guidance's validate-origins fallback requires rejecting opaque origins and comparing parsed scheme/host/port. Its security guide requires strict WebSocket Origin validation. Those rules informed the exact-origin host checks. The restrict-outbound-connections guide was gated behind volatile-feature opt-in. This implementation uses the existing namespace and host policy and does not use Connection Allowlists.

Relevant platform and library references are the WebSocket standard, CSP and the installed Rust library API documentation.

- https://websockets.spec.whatwg.org/
- https://www.w3.org/TR/CSP3/
- https://docs.rs/tokio-tungstenite/0.28.0/tokio_tungstenite/fn.client_async_tls_with_config.html
- https://docs.rs/rustls-native-certs/0.8.5/rustls_native_certs/

No commit, push, merge or deployment was performed.
