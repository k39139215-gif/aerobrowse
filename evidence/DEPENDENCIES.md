# Dependencies introduced during the December 13, 2026 continuation

Phase 0 uses the existing Windows Git and WSL environment. No new dependencies.

Phase 1 uses Python's standard library and the existing locked runtime and
test packages. No new dependencies.

Phase 3 reused the existing Linux Python 3.14.4 environment, bundled tokenizer
vocabulary, tiktoken 0.14.0 and installed test tools. The local certificate
fixture used the existing OpenSSL 3.5.5 command (Apache-2.0). No packages,
lockfile updates, binary dependencies or persistent caches were added.

The CPU-budget recovery reused the same Linux environment without additions.
Phase 4 uses Python standard-library modules and existing Node.js v24.18.0
built-in modules to replay and independently verify archived data. No new
dependency was added.

The verification follow-up reused the existing Windows Python 3.12.10 and
Linux Python 3.14.4 environments, existing test/runtime packages and Node.js
v24.18.0 built-in modules. Python tracemalloc, gzip, hashlib, JSON, XML and
statistics modules provide the additional analysis. GitHub CLI performs
read-only access inspection. No package, lockfile, native binary, licence
obligation or pickle-loading cache was introduced.

Phase 5 adds QuickJS 2026-06-04 under the temporary Linux experiment
directory only. Its MIT licence is retained with the experiment evidence.
Official archive SHA-256 is
`b376e839b322978313d929fd20663b11ba58b75df5a46c126dd19ea2fa70ad2a`.
No runtime package or product lockfile is changed. The comparison reuses
installed Node.js v24.22.2 and its embedded V8. Node and V8 licence metadata
is recorded with the candidate comparison. The HTML tokenizer uses Python's
standard library.
