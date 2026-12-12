# Chunked file transfer

The SDK and engine expose transfer(), and Python/native MCP expose
browser_transfer. Files allow up to 16 MiB, using 256 KiB chunks. Session-state
JSON and the existing inline upload/download API retain their 2 MiB caps.

Upload flow is upload_begin, upload_chunk with contiguous offsets, upload_finish
with a fresh file-input action and generation. Every chunk is 256 KiB except the
last remainder. The most recent identical chunk may be retried. Empty files
are supported. Successful finish consumes the handle and returns a snapshot.

Download flow is download_begin with a same-origin URL, download_chunk at byte
offsets until done, then cancel. Reads can be retried. cancel is idempotent.
There is one staged file per document. Handles expire after 60 idle seconds,
clear timers/listeners when released, and discard data on pagehide. A tab or
session cannot use another document's handle. Upload finalization uses the
existing isolated-world action validation and DOM mutation observer.

The broker buffers whole HTTP bodies, bounded to 16 MiB responses and 17 MiB
request bodies including multipart overhead. Native CDP frames allow 96 MiB
for base64-encoded broker bodies and escaped request entries. SDK/worker/MCP
messages stay chunked. Browser networking continues through the existing
pinned broker and namespace controls. Host filesystem paths are unsupported.

The 16 MiB file cap and 256 KiB chunks are implementation choices made for this
continuation. This supports larger bounded files while retaining predictable
message and broker memory budgets. Hosted CI has not been executed here.

## Final validation

- chunked-isolation-linux.xml records 71 passes and 2 Windows-only quota skips.
  Includes exact 16 MiB upload and download through Python/native MCP, actual
  multipart delivery, byte/hash equality, retries, cancellation, empty and final
  partial chunks, expiry, stale DOM actions, document navigation, cross-client
  ownership, Authorization, egress, Linux namespace/mount and quota enforcement,
  native protocol cleanup/cancellation, and state import rollback.
- chunked-protocol-unit-linux.xml records 107 passes and 1 Linux launch skip.
- chunked-policy-linux.xml records 85 passes and 1 Linux launch skip on the final
  Limits field order. Runs overlap and must not be summed into unique coverage.
- Rust has 16 passing unit tests. Release build, strict Clippy, Rust formatting,
  Ruff, mypy across 22 Python files, JavaScript syntax and whitespace checks pass.
- Fifteen runtime receipts are saved under chunked-isolation-receipts. Sources
  ran from a hash-matched Linux filesystem copy after the Windows-mounted receipt
  destination rejected writes with EINVAL. No test assertion was weakened.
- chunked-source-hashes.json identifies the edited implementation and test sources.

Windows/macOS browser isolation, native WebSockets and files exceeding 16 MiB
remain unsupported. See FINAL-STATUS.md for newer service-worker and Python
WebSocket results. Earlier XML receipts below used the prior 8 MiB cap. The broker buffers whole bounded bodies in memory.
