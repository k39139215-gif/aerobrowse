# Brokered network diagnostics correction

The full browser run reproduced an existing regression: successfully fulfilled
requests were absent from Python network diagnostics, while blocked requests
remained. The standalone rerun and diagnostic trace confirmed that Playwright
page request events did not deliver the fulfilled CDP-broker traffic on this
installed version. The existing real-browser assertion failed before editing.

The page diagnostic collector now subscribes to Network.requestWillBeSent,
responseReceived, loadingFinished and loadingFailed on the same CDP session that
performs request brokering. Request IDs correlate only bounded value records;
URL credentials/query/fragment, headers and bodies are never retained. Console
messages keep their existing page event source. Capacity remains 256 and public
limits remain 1..100. Navigation, BFCache and tab isolation keep their prior reset
contract. Failed iframe traffic cannot reset pending main-document records.

No third-party code or new dependency was copied or added. Installed Playwright
interfaces were inspected only to diagnose event delivery; implementation is ours.

Receipts: diagnostics-rerun.xml and diagnostics-detail-before.xml reproduce the
missing API request. diagnostics-frame-before.xml reproduces the iframe reset.
diagnostics-runtime-final.xml: 41 passed (diagnostic and reliability cases).
diagnostics-unit-final.xml: 25 passed. diagnostics-final.xml intentionally retains
a mistaken invocation without delegated cgroups: 25 unit passes and 2 fail-closed
Fidelity refusals. The portable wrapper supplies the required resource controls.
