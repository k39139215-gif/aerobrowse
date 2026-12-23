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
installed Node.js v24.22.2 with V8 13.6.233.17-node.63. Node's MIT terms
and its bundled third-party notices, including V8's terms, are retained in
[Node-LICENSE](engine-spike/Node-LICENSE). This file matches the installed
`/usr/share/doc/nodejs/LICENSE` byte for byte, with SHA-256
`5888dbb9a1d2b18f2c3e6c5f6af1b39de658372b402a0577b002777f14c62ace`.
The [candidate receipt](engine-spike/engine-comparison.json) records exact
versions and every executable and resolved shared-library path, size and
hash. The QuickJS archive came from the official Bellard release site
recorded in [documentation.json](engine-spike/documentation.json). The
HTML tokenizer uses Python's standard library. No product dependency or
lockfile was changed.

## Native thread diagnosis

The external diagnostic uses the Ubuntu Strace package 6.19+ds-0ubuntu5
(`strace --version` reports 6.19), installed only in WSL. Its primary source
licence is LGPL-2.1-or-later. Component notices are retained in
`thread-diagnostic/strace-copyright.txt`. Strace uses the installed libunwind
stack-tracing support. It is an external observation tool and is absent from
product manifests and lockfiles.

## Rust Turbo source node counting

The Rust pruner now depends directly on html5ever 0.27.0, licensed under
MIT OR Apache-2.0. Scraper already resolved to the same html5ever release in
the lockfile. This adds a direct dependency on its tokenizer API. The resolved
crate version and all other dependency versions remain unchanged.
