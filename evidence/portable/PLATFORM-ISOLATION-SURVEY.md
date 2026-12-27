# Windows and macOS browser isolation survey

Verified on 2026-12-08 in the local checkout at detached HEAD
`67f6b16b913aa95c41dfbc08eee6d38d4282f146`, with existing uncommitted integration
changes. This survey does not enable another platform or certify isolation.

## Current implementation

Python `FidelityEngine._ensure_page()` rejects every non-Linux platform before
Playwright starts. `IsolatedLauncher.command()` requires Linux and bubblewrap.
Rust `FidelitySession::launch()` returns `NETWORK_ISOLATION_UNAVAILABLE` when
compiled for a target other than Linux. Removing these checks would remove a
required boundary; it would not implement an equivalent one.

Linux keeps Chromium and its descendants in network, mount and process namespaces.
The host broker carries permitted traffic through pinned sockets. Chromium receives
only the selected browser distribution, system runtime data and ephemeral writable
storage. This is the contract a new platform backend must preserve.

Windows `ResourcePool` uses Job Objects for quotas and descendant cleanup.
macOS has no resource-pool backend in `runtime.py`; its pool reports
`enforced == False`. Thus macOS needs resource enforcement as well as a browser
network/filesystem boundary.

## Fresh Windows verification

The runtime reports Windows 11, kernel `10.0.26300`, 64-bit Python 3.12.
Read-only DLL probes found these exports:

- `InitializeProcThreadAttributeList`, `UpdateProcThreadAttribute`,
  `CreateProcessW` and `IsProcessInJob` in `kernel32.dll`.
- `CreateAppContainerProfile`, `DeriveAppContainerSidFromAppContainerName` and
  `DeleteAppContainerProfile` in `userenv.dll`.

Export presence proves only API availability. This survey did not create an
AppContainer or run Chromium in one. The older creation/deletion probe in
`CONTINUATION.md` is separate historical evidence.

Command run from this checkout:

```powershell
python -m pytest -p no:cacheprovider tests/runtime/test_resource_limits.py tests/runtime/test_windows_platform.py -q --junitxml=evidence/portable/platform-survey-windows.xml
```

Result: exit 0, **22 passed, 5 skipped**, 1.68 seconds. Skips cover Linux-only
checks. The process also reported a requests dependency compatibility warning and
an unknown `asyncio_default_fixture_loop_scope` pytest option. The receipt overlaps
the earlier Windows run; its count is not additional unique coverage.

These tests verify actual Job Object memory/process denial, worker/descendant
cleanup and browser startup rejection before Playwright. They do not verify a
Windows browser sandbox.

## Windows implementation requirements

Microsoft documents AppContainer isolation for unpackaged applications, including
file, network and child-process restrictions. It is a candidate implementation,
not an unavailable OS feature. Ordinary AppContainer read access is less
restricted than write access, so selecting AppContainer alone does not establish
the Linux filesystem contract.

An implementation must resolve and test these details together:

1. Create an AppContainer process with no network capabilities, a controlled token
   and an explicit inherited-handle list. Attach it to the resource jobs before
   allowing executable code to run. Verify all Chromium descendants retain the
   boundary and quotas.
2. Grant only the browser runtime and a private, disposable profile directory.
   Verify that host credentials, unrelated documents and registry resources remain
   inaccessible, including after renderer compromise or sandbox-disable flags.
   Use a stricter token/ACL design or a VM if ordinary AppContainer access is too
   broad; that choice has not been validated here.
3. Carry CDP through owned IPC handles. The host broker must remain reachable
   through IPC while direct TCP, UDP, DNS, WebRTC and WebSocket destinations remain
   denied, even after CDP interception is detached.
4. Verify brokered HTTP/HTTPS success, forbidden-host positive controls, direct
   egress denial, host-file denial, child-token properties, crash cleanup,
   cancellation and quota exhaustion on the real Windows kernel.

This is missing implementation and acceptance evidence, rather than proof that
Windows cannot provide isolation. Job Objects, proxy settings and browser flags
alone cannot establish the network/filesystem contract.

## macOS implementation requirements

Apple documents App Sandbox resource restrictions through entitlements, including
separate network client/server entitlements and helper-tool sandbox inheritance.
A packaged sandboxed helper is a candidate architecture. Its ability to run the
selected Chromium distribution with usable CDP and the required restrictions is
unverified.

A macOS backend needs a signed helper/browser packaging design, entitlement and
inheritance checks for every child, bounded host IPC, private writable storage,
broker-only network access and aggregate resource/cleanup enforcement. It then
needs the same positive and negative boundary checks on a real macOS host.

This Windows/WSL environment supplies no macOS kernel execution evidence.
Cross-compilation or mocked platform values cannot replace it. No current macOS
support claim, API-deprecation claim or estimate of completion time follows from
this survey.

## Linux through WSL

The existing Linux backend can be run explicitly in WSL. A transparent Windows
SDK bridge is not implemented. Such a bridge needs bounded framing, cancellation,
Linux cgroup ownership and descendant cleanup, plus explicit path and network
semantics. Windows Job membership does not prove quotas for Linux descendants.

## Primary documentation checked

These pages were opened in the in-app browser on 2026-12-08:

- [AppContainer isolation](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation)
- [AppContainer for legacy apps](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-for-legacy-applications-)
- [App Sandbox](https://developer.apple.com/documentation/security/app-sandbox)
- [Embedding a command-line tool in a sandboxed app](https://developer.apple.com/documentation/xcode/embedding-a-helper-tool-in-a-sandboxed-app)

No global firewall rule, network exemption, OS security setting or browser startup
gate was changed. Production code is unchanged by this survey.
