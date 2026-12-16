# Experimental embedding choice

Choose QuickJS 2026-06-04 for M2. It can run inside the Python process with
a small C bridge and no std/os bindings. The available Node v24.22.2 option
embeds V8 13.6.233.17-node.63 and is a complete host runtime. This choice
does not establish that QuickJS outperforms a bespoke V8 embedding.

Ten fresh processes ran in five alternating rounds per option through the
same existing resource wrapper. Each evaluated `6 * 7`, emitted 42, then
blocked while three idle process-tree observations were taken. All ten
exited successfully and their wrapper cgroups were gone. The observer
reported twelve logical CPUs and retained per-run load.

| Metric | QuickJS host median [minimum, maximum] | Node/V8 host median [minimum, maximum] |
| --- | --- | --- |
| Launch to verified result, including wrapper, ms | 75.112 [64.568, 89.748] | 118.601 [106.195, 373.644] |
| Idle tree PSS bytes | 2,177,024 [2,163,712, 2,212,864] | 44,979,200 [44,917,760, 44,990,464] |
| Executable plus resolved shared-library file bytes | 4,696,000 | 133,476,744 |

The startup median gap is within the larger observed range, so no startup
improvement is established. The idle memory and file footprint describe
these two hosts. They include wrapper memory and linked runtime files,
with every path, size and hash in [engine-comparison.json](engine-comparison.json).
File bytes do not represent attributable resident memory. No throughput
or page-navigation measurement was made by this microprobe.

The observed idle footprint favored QuickJS for this embedding experiment,
and the C API permits an in-process host bridge. These observations support
the choice. Workload peak memory remains unmeasured.
No JIT, ECMAScript capability or production safeguard was disabled.
QuickJS's MIT licence and the installed Node/V8 licence bundle are saved
alongside this note. Build warnings and earlier setup failures remain
preserved. The prototype's own bridge exports no filesystem or socket API.
