# AeroBrowse feature verification

Current local checkout is C:\Users\kartik\.codex\worktrees\obscura-page-diagnostics\aero-speed, with uncommitted integration changes. This report supersedes CONTINUATION.md, LIMITS-AND-ROLLBACK.md and the older 8 MiB transfer receipts where their contracts differ.

## Implemented and verified

- Current-origin state import/export, including 2 MiB exact-limit JSON, storage and applicable host-only cookies, through the SDK worker, Python MCP and native Linux operations. Failed imports restore prior storage and affected cookies. Failed rollback closes the browser. Browser death and concurrent page-script changes remain outside the recovery guarantee.
- Chunked upload/download now stages up to 16 MiB in 256 KiB chunks. An additional range-download path streams same-origin resources up to 1 GiB with at most one cached chunk, strong ETag pinning and If-Range validation. Tests exercise a 20 MiB response hash and metadata advertising the exact 1 GiB limit. The 1 GiB first chunk, ignored-range/short-body and changed-resource checks pass on Python and native Linux. Files larger than the staging cap remain unsupported for uploads, and non-range downloads remain capped at 16 MiB. Browser HTTP bodies allow 17 MiB requests and 16 MiB responses. The native CDP event cap is 96 MiB because Fetch includes escaped postData and base64 postDataEntries.
- Python and native Linux service workers register, control a page, synthesize a response and fetch through the pinned broker. A reachable forbidden canary receives zero worker requests. Native service workers pause while interception is installed. Dedicated Worker computation survives 40 creation/termination cycles. Native dedicated/shared Worker networking remains unsupported.
- Python WebSockets relay text/binary messages through validated pinned sockets. Tests verify Cookie, Authorization and Origin headers, denied destinations, message limits and navigation cleanup. WSS uses verified TLS. Exactly one offered subprotocol is supported when the server accepts it. Tests pass trusted WSS, binary framing, untrusted-certificate and hostname-mismatch rejection, server refusal, and multiple-offer rejection. The relay allows eight concurrent sockets, 256 KiB messages, four queued outbound messages, 8 MiB per direction and five-minute lifetime. Cross-origin sockets still lack reliable Chromium-initiating-frame context and browser-selected credential behavior, so remain denied.
- Native same-origin document ws/wss now uses a bounded Rust host relay over CDP bindings. Tests verify text/binary/Blob echo, Cookie/Authorization/Origin, multiple offered protocols, verified WSS, CSP denial, forged binding rejection, 24 connection cycles, idle server push, eight concurrent sockets, rejected extra/iframe sockets and navigation cleanup. Cross-origin/iframe/Worker sockets remain denied. See NATIVE-WEBSOCKET-IMPLEMENTATION.md, which supersedes the earlier denial-only report.
- Real Windows Job Object checks verify memory/process limits and worker/descendant cleanup. Native Windows browser startup fails closed before Playwright starts.

## Local evidence

These runs overlap. Counts must not be added as unique coverage. XML receipts are in the checkout under evidence/portable. The latest socket receipts are also copied to outputs/aero-native-websocket.

| Receipt | Result | Scope |
| --- | --- | --- |
| transfer16-auth-rollback-final.xml | 14 passed | Final 16 MiB transfers, Python/native Authorization, state rollback and implicit portable MCP tests |
| worker-socket-final.xml | 5 passed | Python/native service workers, Python socket text/binary/headers and implicit portable MCP tests |
| websocket-bounds-final.xml | 1 passed, 4 deselected | Final socket message limit and navigation cleanup additions |
| worker-security-final.xml | 41 passed, 3 deselected | Linux native browser, network egress, namespace/mount boundaries and worker flows in Linux filesystem source copy |
| continuation-unit-quota.xml | 102 passed, 1 skipped | Protocol, security, credentials, diagnostics, supervision, actions and SDK/session unit regressions under cgroups |
| native-worker-lifecycle.xml | 3 passed | Dedicated Worker lifecycle and Python/native service-worker flows after fixing unsupported dedicated Worker Fetch.enable |
| native-websocket-denial.xml | 3 passed | Host socket positive control and native isolated socket denial |
| native-websocket-contexts.xml | 6 passed, 20 deselected | Host socket echo and subprotocol negotiation; native page/dedicated/shared Worker denial |
| wss-protocol-final.xml | 6 passed, 4 deselected | Owned trusted/untrusted/mismatched WSS certificates and protocol negotiation |
| socket-current-final.xml | 12 passed, 22 deselected | Current Python/native WSS, protocol, service-worker and native WebSocket boundary regressions |
| streaming-1gb-confirmed-final.xml | 8 passed | Python/native 20 MiB SHA-256 range download plus exact 1 GiB metadata boundary, first-chunk bounds, cancellation and rejection of ignored, short, or changed ranges |
| windows-platform.xml | 22 passed, 5 skipped | Real Windows kernel quotas, cleanup and fail-closed startup. Skips are Linux-only |
| native-websocket-integration-final.xml | 70 passed | Native/browser/MCP/auth/state/transfer/socket regressions before final CSP listener, capacity, pending-close and prototype-tampering adjustments |
| native-websocket-final.xml | 26 passed | Latest native socket/TLS/capacity/iframe/CSP/lifecycle, Python/native service workers, headers, portable state and native protocol regressions |

Rust has 18 passing unit tests. Release build, strict Clippy, rustfmt and focused Ruff/format checks pass. Earlier integrated verification also covered mypy across 23 Python source files and lockfile validation. The first protocol run lacked delegated cgroups and returned RESOURCE_ISOLATION_UNAVAILABLE. Its rerun with the required quota environment passed. Initial native 16 MiB multipart delivery failed at the older CDP frame cap and passed after correcting that cap. No assertion was weakened.

## Remaining work

- Native Windows/macOS browser network and filesystem confinement. The Windows AppContainer lowbox process probe succeeded, but current Playwright launch cannot attach its restricted token while preserving broker/CDP IPC. Job Objects provide resource limits and cleanup only. macOS still needs a sandboxed helper and host verification.
- Cross-origin sockets, native iframe sockets and native dedicated/shared Worker networking remain unavailable. Python supports same-origin ws/wss with zero or one offered subprotocol. Native supports same-origin document ws/wss with up to 16 offered subprotocols. Full native WebSocket API conformance, close-code/reason propagation and extension negotiation remain open.
- Range streaming requires the server to support strong ETags and exact byte ranges. The owned test verifies a full 20 MiB transfer and the exact 1 GiB advertised limit with a bounded first chunk, not a 1 GiB complete read. Streaming uploads are unavailable. Streaming tests passed after the final socket protocol changes.
- Full Chrome profile restoration, IndexedDB/cache/password/extensions, partitioned/domain-cookie backup, HTTP authentication challenges, trusted physical input, page-created popups and host-path file operations.
- Hosted CI on these integrated changes. Six public-site navigations and diagnostics checks passed across Python and native Linux. Local security fixtures use owned endpoints. Public smoke records are in public-sites.json. No commit, push, merge or deployment was performed.
