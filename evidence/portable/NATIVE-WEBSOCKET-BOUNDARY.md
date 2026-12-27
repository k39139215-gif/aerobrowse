# Native WebSocket boundary, 8 December 2026

Native WebSockets are not implemented. The Linux namespace continues to deny
direct socket egress. This is a compatibility limitation, not successful socket
support.

## Current evidence

`native-websocket-contexts.xml`: 6 passed, 20 deselected, 27.57 seconds.
The cases cover the document, dedicated Worker and shared Worker, each with
no subprotocol and with `aero.test`. Each case first performs a successful host
handshake and text echo against the same owned endpoint and verifies its selected
subprotocol. After clearing that receipt, the isolated native browser attempts
the socket, receives a close, and the endpoint records zero completed WebSocket
handshakes. The
session remains usable afterward. These are plain `ws` fixtures; native `wss`
and service-worker WebSockets were not separately exercised.

The initial extended run failed its three empty-subprotocol positive controls:
the installed Python WebSocket client serializes `subprotocols=[]` as an invalid
empty header. Changing the host positive control to pass `None` for no
subprotocol fixed the fixture; the browser still receives its actual empty list.
No isolation assertion was removed.

Reproduce from Windows:

    wsl.exe -d Ubuntu -u root --exec /bin/bash /mnt/c/Users/kartik/.codex/worktrees/obscura-page-diagnostics/aero-speed/scripts/run-portable-linux.sh tests/test_native_fidelity.py -k websocket --junitxml=evidence/portable/native-websocket-contexts.xml

The current checkout is detached at `67f6b16b913aa95c41dfbc08eee6d38d4282f146`
with existing uncommitted integration changes. This run uses the existing native
release binary, unchanged by this work. The installed Chrome for Testing reports
`159.0.8154.6`. Focused Ruff lint/format and Git whitespace checks pass.

## Current transport boundary

The native Rust engine launches Chromium inside a private Linux network namespace.
Its only inherited host communication channels are bounded CDP stdin and stdout
pipes. `Fetch.fulfillRequest` returns finite HTTP response bodies. Chromium's
`Network.webSocket*` CDP methods report socket lifecycle and frames, but do not
provide an operation that injects a server handshake or sends frames. The pipe is
a serialized CDP command transport, not a browser socket transport.

Enabling a local listener or generic proxy in the namespace would give the page
network access outside `NetworkPolicy`. A safe native implementation needs a
separate brokered bidirectional channel, a browser-side adapter for page and
worker contexts, server certificate verification, and explicit bounds and
teardown. This checkout has none of those components. The Python Fidelity engine
has its own Playwright WebSocket route and validated socket broker and remains
available on supported Linux isolation. Native Rust continues to fail closed.

Windows AppContainer lowbox process creation was probed, but the current
Playwright/Python launch path cannot attach a restricted token while preserving
the broker and CDP channel. macOS likewise lacks a sandboxed launch helper and
host verification. Both native browser paths remain fail-closed. Job Object
resource limits do not provide Windows network or filesystem confinement.

No proxy exception, namespace relaxation, TLS bypass, or unverified platform
fallback was added. Native WebSockets and Windows/macOS browser confinement need
an implementation of the broker-to-browser transport and OS launch boundaries
before they can be enabled.

The Python implementation is available through the Python Fidelity engine. Its
owned WSS/protocol test receipt is `wss-protocol-final.xml`, and the combined
current socket receipt is `socket-current-final.xml`.
