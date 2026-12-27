# Native memory and lifecycle run · failed thread gate

## Result

The registered five-minute warmup and thirty-minute measurement completed on
the frozen native recovery build. Independent replay confirmed the evidence and
found one failed acceptance rule. The native parent thread count changed from
15 to 16 at cycle 250, 839.90 seconds after measurement timing began, then
remained at 16. The protocol requires thread count to stay equal to the first
post-warmup cleanup count, so this run fails. The recorded data does not include
thread identities or names. Its cause remains unknown.

## Measurements

| Check | Result |
| --- | --- |
| Warmup and measured duration | 300 seconds and 1,800 seconds |
| Browser lifecycle cycles | 613 |
| Exact independent token checks | 1,840 passed |
| Complete PSS peaks | 613 of 613 cycles |
| Scheduled samples | 211 of 211, maximum lateness 0.00181 seconds |
| Native parent cleanup threads | 15, then 16 from cycle 250 onward |
| Native parent cleanup file descriptors | 9 throughout |
| Child processes and active sessions after close | 0 throughout |
| RSS maximum minute-minimum growth | 0.4646% |
| Projected thirty-minute RSS growth | 0.1640% |
| Surviving observed process identities | 0 |
| Remaining wrapper cgroup | No |
| Gate | Failed only on thread stability |

The source archive covered 1,864 files and matched at both boundaries. Its
source digest was
`5d9d43a9a0c0fb91c94d17f4d7521b6cebe4f42419ca06f95bfe1bc3af0a1e9a`. The
binary digest was
`41ba85e1babd146a4dedb81802912cf913cc2ec7ed9b1290e073db140e07e6f8`. The
frozen source commit was `4854c3e11ca0e4af21b1ae4830356771cf179244`.

## Verification and retained evidence

The independent replay in [verification.json](verification.json) reports
`replay_verified: true` and `registered_gate_passed: false`, with only
`threads` in the violation list. Raw operation, PSS, cleanup, schedule and
freeze records are retained under [run](run/), with the captured progress output
in [driver.log](driver.log). Runtime receipts carry
timestamps from December 19, 2026 14:49:55 UTC through 15:25:05 UTC. This
conflicts with the client date context of December 14, 2026 and remains an
unresolved evidence chronology issue.

The three replay unit tests passed. Ruff lint and format checks passed for the
replay script and its tests. No product code changed in this milestone. The
next step is to instrument a short reproduction with thread names and IDs,
establish the source of the late thread, and fix it test-first without changing
the registered stability criterion.
