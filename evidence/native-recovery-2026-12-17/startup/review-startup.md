# Startup review

**ISSUES**

**Reviewed source.** Base commit 4798b0dc2f620b336581d11687fd9cfc18d83505. Working-tree aerobrowse/engine.py SHA-256 5ba03fbc1d1f5ccc29f14fb1758a76997f6c6ef1c0363e4c48b2eaab53c6df36. Tokenizer source SHA-256 65b3b04d8b5a553d5c3dc3851db6deb71dbfcddb3b03517ddc6ae1da47efa1f1. Method was read-only inspection of source and call sites, plus the parent's reported 12-test focused run and Rust 27-test run. I did not run gates or performance tests.

1. **The Python change defers engine-module import, but still imports the large security module during every browser construction.** AeroBrowser.__init__ imports aerobrowse.security.NetworkPolicy at line 41 and instantiates it when policy is absent. That module imports http.client, ssl, idna, and synchronization primitives. The new regression test only proves modules are absent immediately after from aerobrowse.engine import AeroBrowser. It never constructs a default AeroBrowser. The proposed test therefore overstates lazy behavior. This is directly relevant to the typical launch-and-fetch cold path because construction still synchronously incurs the security import. **Recommendation.** Add a failing-first constructor test and restructure policy initialization only if the public type and policy invariants permit it. Otherwise describe the narrower import deferral accurately and keep it only if end-to-end measures improve.

2. **No behavioral or security regression is established in the reviewed Python fetch path.** AeroBrowser.fetch still uses the same policy object, the existing static network transport, and exact output measurement. TurboEngine remains created with that policy, and close closes it when present. The added prewarm wrapper invokes the existing daemon warmup, whose failure is suppressed by the current tokenizer implementation while actual encoding still returns TOKENIZER_ERROR. This is source analysis, not a runtime gate.

3. **No Rust correctness defect is established in the tokenizer helper.** The shared OnceLock<Result<CoreBPE, String>> prevents duplicate initialization, and panic conversion retains the public tokenizer error. The review cannot establish a latency improvement without paired measurement.

**Disposition.** Do not call the Python construction path fully lazy yet. The narrow engine.py import drop is real by code path, but its user-visible effect is unmeasured and the constructor remains a synchronous import boundary.

