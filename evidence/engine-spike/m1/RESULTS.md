# M1 arena and static serialization result

M1 passed two focused tests and the three registered static SSR payload
checks. Forms, tables and routing retained all expected strings and actions,
all twelve registered table cells and all registered action states. The
existing scorer found zero hidden-marker leaks. The serialized tree is
fed through AeroBrowse's existing extractor and real tokenizer. This is
shared output logic, and M1 does not establish an independent extractor.

The [red receipt](red.txt) records the missing arena module before its
implementation. [Green](green.txt) records two passing tests from Linux
storage. [Scoring](scoring.json) retains complete outputs and scores.
The arena preserves ordered children, attributes, raw script contents and
escaped text. Node exhaustion fails explicitly. It uses Python's standard
HTMLParser and is not a complete HTML5 parser.

Lazy-ssr contains JavaScript-delivered late content and remains in the M2
gate. Frames and shadow DOM remain assigned to M3. No fixture, oracle or
product path changed. The spike's Python modules passed scoped Ruff.

QuickJS was downloaded into temporary Linux storage from the official
archive. The initial Make invocation had a macro-quoting error. Direct
compiler arguments built the library successfully. An export command then
hit the Windows worktree pointer from WSL. Exporting with Windows Git and
extracting into Linux storage resolved it. Setup failures are retained
separately and did not produce a candidate or compatibility measurement.
No engine implementation source was inspected.
