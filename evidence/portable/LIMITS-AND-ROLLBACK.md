# Transfer limits and failed state imports

Verified on 8 December 2026, Asia/Calcutta.

The previous 256 KiB inline file and session-state cap is now 2 MiB in Python
SDK/process workers and both Python/native Linux MCP servers. MCP ingress is
8 MiB, base64 upload strings allow 2,796,204 characters, and Python request
bodies allow 4 MiB to accommodate multipart data, matching the native limit.
Worker and MCP serialization use compact UTF-8 JSON. Existing frame deadlines,
shape limits, network validation, namespaces and kernel resource limits apply.
The later chunked file implementation is recorded in CHUNKED-TRANSFERS.md.
The 2 MiB cap below describes the original inline file and state APIs.
State is measured as compact UTF-8 JSON.

A failed import restores previous storage and touched cookies, including cookie
expiry and source metadata. If recovery fails or the original document changes,
the affected browser closes. Concurrent page-script writes and browser/process
death cannot be recovered as a transaction. State exports contain secrets.

## Verification

- limits-browser-linux.xml has 69 passes and 2 Windows-only skips, 258.929 s.
  Includes Authorization, native browser/MCP, network egress and kernel quotas.
- limits-protocol-linux.xml has 77 passes, 204.073 s. Includes Python/native
  protocol boundaries, cancellation, transfer and rollback flows.
- exact-two-mib-linux.xml has 9 passes, 97.330 s. Final exact 2 MiB state/file
  payloads, oversized rejection, UTF-8/escaping, multipart submission, SDK worker
  persistence, cookie rejection, quota-failure rollback, and document change.
- Separate broker/security/browser-credential checks had 79 passes and 1 skip.
- Rust unit tests had 16 passes. Release build, strict Clippy, cargo formatting,
  touched Python Ruff checks, mypy across 22 source files, JavaScript syntax and
  Git whitespace checks passed. Hosted CI has not run here.

Runs overlap and must not be added into a unique-test count. Browser tests use
owned local servers and isolated WSL Linux Chromium. Windows/macOS browser
isolation remains outstanding. Service workers and bounded Python WebSockets
were added later. See FINAL-STATUS.md.
