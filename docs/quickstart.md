# AeroBrowse quickstart

This guide takes you from a fresh checkout to a live fetch and a generation-bound
browser action. Use Python 3.11+.

## 1. Install

```sh
python -m pip install -e .
python -m playwright install chromium
```

The Turbo HTTP engine works on supported Python platforms. The Fidelity browser
engine requires Linux, `unshare`, and permission to create user and network
namespaces. It intentionally fails closed when those prerequisites are absent.
Do not add `--privileged`, disable container seccomp, or bypass the isolation
check to make it start.

## 2. Fetch a page

```sh
aerobrowse fetch https://example.com
```

The command prints JSON containing the extracted Markdown, selected engine,
and token measurements. For a Python integration:

```python
from aerobrowse import AeroBrowser

with AeroBrowser(default_mode="auto") as browser:
    result = browser.fetch("https://example.com")
    if not result["success"]:
        raise RuntimeError(result["error"])
    print(result["markdown"])
    print("Engine:", result["engine"])
    print("Token metrics:", result["original_tokens"], result["extracted_tokens"])
```

## 3. Run a live browser action

For executable actions, explicitly start in Fidelity. This requires the Linux
isolation prerequisites above; Turbo action candidates are not executable.

```python
from aerobrowse import AeroBrowser

with AeroBrowser(default_mode="fidelity") as browser:
    page = browser.fetch("https://example.com")
    if not page["success"]:
        raise RuntimeError(page["error"])

    for item in page["actions"]:
        print(item["label"], item["id"], item["executable"])

    # Example.com exposes a "Learn more" link.
    link = next(item for item in page["actions"] if item["label"] == "Learn more")
    result = browser.click(link["id"], page["generation"])
    if not result["success"]:
        raise RuntimeError(result["error"])
    print(result["markdown"])
```

Action IDs are bound to the snapshot's `generation`. Always pass both values
from the same snapshot. A new snapshot or DOM mutation invalidates old IDs.
If an action returns `STALE_ACTION_ID`, request a fresh snapshot and select
the action again; never retry a stale ID blindly.

## 4. Connect an MCP client

Add this server entry to your MCP client's configuration, substituting the
absolute path to the Python interpreter in the environment where AeroBrowse
is installed:

```json
{
  "mcpServers": {
    "aerobrowse": {
      "command": "/absolute/path/to/python",
      "args": ["-m", "aerobrowse.mcp_server"]
    }
  }
}
```

Restart the MCP client. Call `browser_navigate` with a URL and retain the
returned `session_id`. Choose an action from the returned snapshot and call
`browser_click` with that same session ID, action ID, and generation.
Use the matching session ID for later snapshots and actions. Sessions are
owned by the MCP transport connection; an ID is not transferable to another
client.

## 5. Verify the checkout

```sh
python -m pytest
python -m ruff check aerobrowse tests benchmarks
python -m ruff format --check aerobrowse tests benchmarks
```

The default suite is offline and excludes the separately marked live-tokenizer
and browser integration tiers. See the main [README](../README.md) for the full
verification matrix, network policy, limitations, and security model.
