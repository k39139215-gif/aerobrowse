# Windows platform verification

Date: 2026-12-08. Checkout HEAD: `67f6b16b913aa95c41dfbc08eee6d38d4282f146` plus uncommitted changes. This is local evidence, not hosted CI evidence.

Command, run from the checkout on Windows:

```powershell
& 'C:\Users\kartik\AppData\Local\Programs\Python\Python312\python.exe' -m pytest -p no:cacheprovider tests/runtime/test_resource_limits.py tests/runtime/test_windows_platform.py -q --junitxml=evidence/portable/windows-platform.xml
```

Result: exit 0; **22 passed, 5 skipped** in 1.18 seconds. Skips are Linux-only tests. The environment reports an unknown `asyncio_default_fixture_loop_scope` pytest option and a requests dependency compatibility warning. These were not hidden.

Verified on the real Windows kernel:

- Job memory limit rejects a 512 MiB allocation inside a 128 MiB job.
- Active-process limit of one rejects spawning a child.
- Closing the session job terminates its worker and descendant.
- Closing the aggregate resource pool terminates its worker and descendant.
- Windows Fidelity returns `NETWORK_ISOLATION_UNAVAILABLE` before starting Playwright.

Ruff check and format check for `tests/runtime/test_windows_platform.py` passed using the existing WSL Python environment. No production runtime file changed for these checks.

The initial cleanup test incorrectly required a nonzero process exit status after job handle closure. The observed Windows status was zero despite termination. The test now requires bounded process exit and verifies the descendant is gone; termination status is not the cleanup contract. The original failed run was 1 failed, 21 passed, 5 skipped.

## Remaining platform boundary

Windows Job Objects enforce resource quotas and descendant lifetime. They do not supply the Linux browser network and filesystem namespace boundary. Native Windows Fidelity remains unavailable and fails closed. No AppContainer or native Windows network/filesystem confinement has been implemented or verified here.

Ubuntu WSL is present with the existing Linux Python/bubblewrap runtime and a writable cgroup2 mount. Running the Linux backend explicitly in that environment is distinct from a transparent Windows SDK bridge. Such a bridge must establish Linux cgroups, propagate lifecycle cancellation and clean up Linux descendants, enforce framed IPC limits, and handle Windows/WSL path and local-server networking differences. Windows Job membership alone cannot be treated as proof of Linux descendant quotas.

No macOS execution was available. No claim of native macOS support, hosted CI success for these uncommitted changes, or performance improvement follows from this verification.
