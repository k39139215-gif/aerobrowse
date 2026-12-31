"""Action semantics across source pruning, the Rust adapter and isolated MCP."""

import asyncio
import os
import sys

import pytest

from aerobrowse import SemanticPruner
from aerobrowse.output import compact_action
from aerobrowse.tokens import measure_output
from benchmarks.compatibility.fixtures import fixture_servers


@pytest.mark.parametrize("side", [0, 1])
def test_available_control_follows_state_not_ordinal(side):
    html = "".join(
        f'<button id="private-{i}" {"disabled" if side == i else ""}>{name}</button>'
        for i, name in enumerate(("Upper", "Lower"))
    )
    actions = SemanticPruner().prune(html)["actions"]
    assert [a["id"] for a in actions] == ["1", "2"]
    assert [a["disabled"] for a in actions] == [side == 0, side == 1]
    assert not any(a["executable"] or a["visible"] is not None for a in actions)
    assert "private-" not in str(actions)


MARKUP = """
<fieldset disabled><legend><button>Keep</button></legend>
<legend><button>Skip</button></legend><input type=checkbox checked aria-label=News></fieldset>
<span id=ref>Publish</span><span id=cost>Fee applies</span>
<span hidden id=hidden>PRIVATE</span><span id=area>Invoices</span>
<form id=owner>Quarterly <textarea hidden>PRIVATE</textarea></form>
<aside><mark><button aria-label=Fallback aria-labelledby=ref aria-pressed=mixed
 aria-describedby="hidden cost missing" aria-controls=area form=owner
 aria-expanded=false tabindex=-1 title="Review first">Go</button></mark></aside>
<input type=number min=-1 max=3.5 step=0.5 aria-invalid=grammar value=987654>
<input type=email autocomplete="shipping email" multiple maxlength=72 inputmode=email>
<a href="https://example.org/path?PRIVATE#PRIVATE" download="PRIVATE.pdf"
 target=_blank rel="alternate PRIVATE" hreflang=es>Manual</a>
"""


def check_semantics(actions, live=False):
    keep, skip, news, publish, amount, email, link = actions
    assert [a["disabled"] for a in (keep, skip, news)] == [False, True, True]
    if live:
        assert news["checked"] is False and not news["executable"]
        assert publish["executable"] and publish["id"].endswith(":4")
        assert "default_checked" not in news["attributes"]
    else:
        assert news["attributes"]["default_checked"] is True and "checked" not in news
        assert not any(a["executable"] for a in actions)
    assert publish["label"] == "Publish"
    assert (
        publish["attributes"].items()
        >= {
            "aria-pressed": "mixed",
            "aria-expanded": "false",
            "tabindex": "-1",
            "description": "Fee applies",
            "controls": "Invoices",
            "form_owner": "Quarterly",
            "title": "Review first",
            "context": ["mark", "aside"],
        }.items()
    )
    assert (
        amount["attributes"].items()
        >= {"min": "-1", "max": "3.5", "step": "0.5", "aria-invalid": "grammar"}.items()
    )
    assert (
        email["attributes"].items()
        >= {
            "multiple": True,
            "maxlength": "72",
            "autocomplete": "shipping email",
            "inputmode": "email",
        }.items()
    )
    assert (
        link["attributes"].items()
        >= {
            "target": "_blank",
            "rel": "alternate",
            "hreflang": "es",
            "download_type": "pdf",
        }.items()
    )
    assert "PRIVATE" not in str(actions) and "987654" not in str(actions)


def test_source_semantics_are_compact_and_measured():
    result = SemanticPruner().prune(MARKUP)
    check_semantics([compact_action(a) for a in result["actions"]])
    assert result["serialized_output"] == measure_output(result)["serialized_output"]


def test_paged_diff_detects_state_change_without_reassigning_ids():
    from aerobrowse.views import Capture

    def capture(state, previous=None):
        page = SemanticPruner().prune(
            "<button>Same</button>"
            f'<button aria-selected="{state}" aria-haspopup=listbox>Same</button>'
        )
        return Capture({**page, "url": "https://example.org"}, previous)

    change = capture("true", capture("false")).read(512, ("r", "s"))
    assert change["changed"] and not change["markdown"]
    assert change["changes"]["actions"] == {"start": 1, "removed": 1, "inserted": 1}
    assert change["actions"][0]["id"] == "2"
    assert change["actions"][0]["attributes"]["aria-selected"] == "true"
    assert measure_output(change)["serialized_output"]["tokens"] <= 512


def test_relationships_are_bounded_and_do_not_copy_select_values():
    page = SemanticPruner().prune(
        "<span id=desc>Use <select><option value=PRIVATE>One</option></select> tail</span>"
        "<span id=other>First</span><span id=large>" + "q" * 161 + "</span>"
        '<button aria-describedby="other desc" aria-controls=large form=other>Run</button>'
        '<button aria-describedby="desc other desc other desc" aria-checked=mixed '
        "aria-busy=false lang=fr-CA aria-keyshortcuts=Control+Shift+Y>Reset</button>"
    )
    first, second = page["actions"][1:]
    assert first["attributes"] == {
        "description": "First Use tail",
        "readonly": False,
        "required": False,
    }
    assert second["attributes"] == {
        "aria-checked": "mixed",
        "aria-busy": "false",
        "lang": "fr-CA",
        "aria-keyshortcuts": "Control+Shift+Y",
        "readonly": False,
        "required": False,
    }


def test_nested_disabled_and_hidden_first_legend():
    html = """<fieldset disabled><legend hidden>Invisible</legend>
    <legend><button>Locked</button></legend><fieldset><legend><input></legend></fieldset>
    </fieldset><button aria-disabled=TRUE>Blocked</button><input type=radio>"""
    actions = SemanticPruner().prune(html)["actions"]
    assert [a["disabled"] for a in actions] == [True, True, True, False]
    assert actions[-1]["attributes"]["default_checked"] is False


def test_private_and_unrelated_changes_do_not_distinguish_actions():
    def actions(secret):
        return SemanticPruner().prune(f'''
        <input type=password value="{secret}" pattern="{secret}" data-id="{secret}">
        <button id="{secret}" aria-pressed="{secret}" aria-describedby=absent
          aria-controls=private tabindex="{secret}" title="{"x" * 500}{secret}">Choose</button>
        <textarea id=private>{secret}</textarea>
        <a href="https://example.org/?token={secret}#{secret}" download="{secret}.csv">Get</a>''')[
            "actions"
        ]

    first = actions("one-private-token")
    assert first == actions("another-secret") and "one-private-token" not in str(first)
    assert first[1]["attributes"] == {"readonly": False, "required": False}


@pytest.mark.native_contract
def test_rust_turbo_semantics_through_public_adapter():
    from aerobrowse.security import NetworkPolicy
    from aerobrowse.turbo import TurboEngine

    binary = os.environ.get("AEROBROWSE_RUST_TURBO_BINARY")
    if not binary:
        pytest.skip("requires built Turbo worker")
    engine = TurboEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    try:
        with fixture_servers({"/": MARKUP}) as base:
            result = engine.fetch(base + "/")
            assert engine.backend == "rust" and result["success"], result
            check_semantics(result["actions"])
    finally:
        engine.close()


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="isolated Linux browser")
@pytest.mark.parametrize("native", [False, True])
def test_live_semantics_over_mcp(native):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from playwright.sync_api import sync_playwright

    env = {
        **os.environ,
        "AEROBROWSE_ALLOW_NETWORKS": "127.0.0.1/32",
        "AEROBROWSE_NATIVE_ALLOW_NETWORKS": "127.0.0.1/32",
    }
    binary = env.get("AEROBROWSE_NATIVE_BINARY")
    if native and not binary:
        pytest.skip("requires native MCP")
    with sync_playwright() as pw:
        env["AEROBROWSE_CHROMIUM"] = pw.chromium.executable_path
    params = StdioServerParameters(
        command=binary if native else sys.executable,
        args=["native-mcp"] if native else ["-m", "aerobrowse.mcp_server"],
        env=env,
    )

    async def run(url):
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            result = await client.call_tool(
                "browser_navigate", {"url": url, "force_js": True, "compact": True}
            )
            page = result.structuredContent
            assert page["success"], page
            await client.call_tool("browser_close", {"session_id": page["session_id"]})
            return page

    html = MARKUP + "<script>document.querySelector('input').checked=false</script>"
    with fixture_servers({"/": html}) as base:
        page = asyncio.run(run(base + "/"))
    check_semantics(page["actions"], live=True)
    assert "[input checkbox News]" in page["markdown"]
