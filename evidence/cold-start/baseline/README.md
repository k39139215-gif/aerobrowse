# Static cold baseline · December 13, 2026

Measured before product edits at ebf35b757c43afd9debb46bd428ce7a58cf4d4c0.
All 1,081 Linux files matched the [source manifest](before.json) on resumption.
[Raw observations](cold-before.jsonl) and [console output](cold-before.log)
cover three alternating rounds on WSL Ubuntu, Python 3.14.4. Each cell starts
fresh interpreters for the cold run, the instrumented run and the MCP probe.
The owned HTTPS server uses a temporary certificate trusted only in those
children. Hostname checking and certificate verification are required.

| Milliseconds, median [min, max] | Linux filesystem | /mnt/c |
| --- | ---: | ---: |
| Cold launch through first fetch | 469.94 [467.08, 607.59] | 1,251.95 [1,242.73, 1,277.66] |
| Launch to Python entry | 23.87 [19.83, 24.18] | 63.75 [60.59, 65.89] |
| Imports | 201.58 [199.46, 203.00] | 896.25 [893.24, 998.35] |
| First cl100k_base load | 209.26 [196.64, 301.10] | 228.16 [223.14, 233.70] |
| First prune | 8.86 [6.68, 9.54] | 21.17 [16.83, 25.65] |
| TLS context plus connect | 11.00 [10.44, 11.27] | 16.39 [15.96, 22.37] |
| First envelope after 500 ms MCP idle | 270.82 [228.03, 282.40] | 275.12 [268.97, 282.27] |

The breakdown uses the separate profile runs with explicit tokenizer load.
Components can omit work and their medians do not sum to the cold median.
The connect measurement includes TCP. MCP times cover only envelope creation.
No second transport shared its context, and none of six MCP probes had an
encoding ready after idle. The cold runs used the project tokenizer. Playwright
was absent on the static path. The two filesystems share the same Linux venv.

To reproduce at this revision, run the [harness](cold.py) with the prepared
Linux Python, two absolute checkout paths and a fresh output path.

```sh
python cold.py /path/on/linux /mnt/c/path/to/checkout /tmp/cold-before.jsonl
```
