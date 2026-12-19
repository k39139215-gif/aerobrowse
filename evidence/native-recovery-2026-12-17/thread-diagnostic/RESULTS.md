# Native thread diagnosis

## Result

The corrected 900-second diagnostic reproduced the post-warmup thread change and identified its creation site. The first measured cleanup sample had 15 threads. At 469.218 seconds after the measurement clock began, TID 30880 appeared and the count became 16. Its name was `tokio-rt-worker`. The external Strace stack for the `clone3(CLONE_THREAD)` event passes through `pthread_create` and Tokio's blocking pool while the native session is writing through Tokio stdout.

The run is a diagnostic reproduction. It is not a registered soak result. The 900-second run cannot close the 300-second warmup plus 1,800-second registered measurement gate, and its shortened resource assessment also reports RSS and scheduled-sample violations. No registered acceptance criterion was changed.

## Independent replay

The independent replay passed for the retained diagnostic inputs.

| Check | Result |
| --- | ---: |
| Diagnostic elapsed time | 901.958 seconds |
| Lifecycle cleanup rows | 245 |
| Exact token checks | 736 |
| Complete PSS peaks | 245 of 245 |
| Complete thread identity traces | 245 of 245 |
| Scheduled samples | 91 |
| Post-warmup thread counts | 15, then 16 |
| Thread identity transition | TID 30880 added at 469.218 seconds |
| Post-close child processes and active sessions | 0 throughout |
| Surviving process identities | 0 |
| Source files verified at both boundaries | 12 of 12 |
| Binary SHA-256 | `41ba85e1babd146a4dedb81802912cf913cc2ec7ed9b1290e073db140e07e6f8` |

The first two diagnostic launches are retained as harness failures. r1 lacked the permission required for cgroup setup. r2 used a nonexistent Chromium path and failed before navigation. r3 used the verified installed path and reached the owned fixture.

## Instrumentation and limits

Strace 6.19 was attached to all native parent TIDs after executable and SHA verification. It traced `clone` and `clone3` with kernel stacks and did not follow Chromium descendants. The trace and package copyright are retained beside the raw diagnostic files. The trace proves the worker creation path for r3. The historical 1,800-second failure did not retain thread identities, so this does not prove that every historical transition had the same stack.

No product code changed for this diagnostic milestone.
