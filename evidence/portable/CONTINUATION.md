# Unsupported-feature retry: 7 December 2026

Superseded transfer limits and import-failure behavior are updated in LIMITS-AND-ROLLBACK.md.

Checkout: C:\Users\kartik\.codex\worktrees\obscura-page-diagnostics\aero-speed.
Existing dirty changes were retained. No commit, push, merge or deployment.
The previously completed Authorization implementation was not replaced.

## Implemented and exercised

- Portable current-origin state through Python SDK, process worker, Python MCP,
  and native Linux MCP/native session operations. Versioned explicit JSON carries
  localStorage, sessionStorage and applicable host-only, unpartitioned cookies,
  including HttpOnly values. Maximum 2 MiB and 100 cookies. Caller saves state;
  a fresh session navigates to the same origin before import. Storage is replaced;
  cookies merge as session cookies. Browser profile directories are never mounted.
- One inline base64 file up to 2 MiB assigned to a fresh file-input action.
  Exact action generation/state validation and synthetic input/change events.
  Real owned HTTP receivers verified raw and multipart submission bytes.
- Same-origin inline download up to 2 MiB through Chromium fetch and the
  existing pinned broker. No host output paths. Disk downloads remain denied.
  Existing broker limits bound network buffering before the inline-result limit.
- Bounded transport input cap increased to 8 MiB; Python shape string cap
  2796204 characters. Other schema, nesting, quota, deadline and egress controls
  remain in place. Oversized frame regressions were updated to the actual bound.

## Verification receipts

1. `browser-linux.xml`: 82 passed, 0 skipped, 260.82 seconds. Includes portable
   SDK/MCP, Authorization, native Fidelity/MCP/protocol, browser credentials,
   namespace boundary and all existing prohibited-egress vectors. This run
   predates the final added multipart/path-scoping assertions and minor native
   optional-action validation; those are covered by the next run.
2. `portable-and-protocol-linux.xml`: 55 passed, 0 skipped, 119.33 seconds.
   Final portable SDK and both MCP runtimes, raw and multipart uploads, exact
   256 KiB acceptance, oversized rejection, cookie/path scope, Authorization
   exclusion, state restoration after session destruction, blocked-destination
   recovery, foreign-client denial and the full tests/mcp directory. This
   overlaps the first receipt; counts are not a unique-test total.
3. Separate broker/transport/diagnostics run: 41 passed in 6.23 seconds using
   tests/test_cdp_broker.py tests/test_transport_pool.py tests/test_transport_tls.py
   tests/security/test_broker_boundary.py tests/test_page_diagnostics.py
   tests/test_diagnostics_contract.py.
4. Final Rust unit suite: 16 passed. Release build, cargo fmt --check and strict
   Clippy all-targets/all-features passed. Python touched-source Ruff and mypy
   (7 source files) passed. Missing types-psutil was installed only into the
   existing WSL environment. Existing unrelated observability Ruff issues were
   not used to judge this feature.
5. Wheel built successfully in /home/kartik/aerobrowse-linux/portable-dist and
   archive inspection confirmed aerobrowse/portable_runtime.js is packaged.
   Existing setuptools metadata deprecation warnings remain unrelated.

Reproduce browser checks from Windows with WSL root:

    wsl.exe -d Ubuntu -u root --exec /bin/bash /mnt/c/Users/kartik/.codex/worktrees/obscura-page-diagnostics/aero-speed/scripts/run-portable-linux.sh tests/browser/test_portable_sdk.py

The local helper creates a unique cgroup subtree, enters a child driver, drops
uid/gid to 1000, and cleans its subtree. It uses the existing supported 256-task
session quota; the current Chromium build hits the default 64-task limit.
The broader namespace/egress tests and tests/mcp must run separately because
existing tests import different conftest modules by the same bare name.
CI was updated with separate invocations; hosted CI has not been run here.

## Windows and macOS investigation

Verified Windows Python win32, kernel version 10.0.26300. AppContainer,
Job Object and WFP entrypoints are present. Creating a temporary AppContainer
profile returned HRESULT 0; deleting it also returned HRESULT 0. No temporary
profile was retained. This is only a capability probe, not browser isolation.
Python Fidelity was actually invoked and returned NETWORK_ISOLATION_UNAVAILABLE
with no browser created. Rust still explicitly refuses non-Linux launch.
Windows cargo +stable reports 1.100.0, but rustc +stable reports an incomplete
installation (missing toolchain manifest). Native Windows isolation was NOT
implemented or claimed: suspended AppContainer process launch, restricted
filesystem permissions, inherited CDP handles, bounded process-tree cleanup,
resource enforcement and broker-only egress still need implementation and real
positive/negative boundary tests. No global firewall or security setting changed.

No macOS runtime or configured SSH host was found in the exposed environment.
macOS support remains unimplemented and unverified; a new chat does not supply it.

## Still unsupported / bounded contract limits

This intermediate snapshot predates service-worker and bounded Python WebSocket
support. See FINAL-STATUS.md for current results.
The existing browser egress regression vectors passed; no bypass was enabled.
No unrestricted host Chrome profile, IndexedDB, cache, password, extension,
partitioned/domain-cookie or cookie-expiry backup. State exports contain secrets
and caller storage protection is required. Failed imports restore previous storage and touched cookies. Failure to restore
closes the browser with STATE_ROLLBACK_FAILED. Browser death and concurrent page
script changes remain outside the recovery guarantee.
Trusted physical input, page-created popups, host-path file operations and ordinary
disk downloads remain unsupported. These are owned-fixture results, not universal
site compatibility or independent isolation certification.
