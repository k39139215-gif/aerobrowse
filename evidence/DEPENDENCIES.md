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
