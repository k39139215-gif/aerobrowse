# Contributing

AeroBrowse is an open-source project for developers. Contributions that improve
correctness, clarity, security or supported workflows are welcome.

Use Python 3.11 or newer, the locked environment (`uv sync --locked --extra dev`)
and a current stable Rust toolchain. The README and quickstart explain the Linux
browser setup and verification commands.

For behavior or security changes, add a regression test using a controlled local
fixture. Do not make CI depend on public websites. When reporting performance,
include the machine, software versions, settings, failures and tokenizer version.
Token savings must come from a tokenizer, not character counts.

Keep existing interfaces when safe. If a security restriction changes how a tool
works, describe the change in CHANGELOG.md. Before submitting, run the relevant
Python or Rust checks and include the result in your pull request.
