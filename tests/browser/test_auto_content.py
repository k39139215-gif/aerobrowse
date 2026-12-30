"""Auto must resolve the initial response before a later snapshot could repair it."""

import sys

import pytest

from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import cases, fixture_servers
from benchmarks.compatibility.metrics import score

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(sys.platform != "linux", reason="isolated Chromium"),
]


def automatic():
    return AeroBrowser(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))


@pytest.mark.parametrize(
    "case",
    [c for c in cases() if c.get("feature") in {"shadow", "lazy"}],
    ids=lambda c: c["id"],
)
def test_auto_content_first_response(case):
    with fixture_servers() as origin, automatic() as browser:
        for _ in range(2):
            first = browser.fetch(origin + "/" + case["id"])
            assert first["success"], first
            result = score(case, first, origin)
            assert not result["missing_strings"], result
            assert not result["leaked_strings"], result
            assert not result["missing_actions"], result
            assert not result["extra_actions"], result


def test_unreadable_declarative_shadow_is_not_a_complete_document():
    html = """<p>News</p><div><template shadowrootmode='closed'>
        <p>Unavailable detail</p></template></div>"""
    with fixture_servers({"/closed": html}) as origin, automatic() as browser:
        for _ in range(2):
            first = browser.fetch(origin + "/closed")
            assert not first["success"], first
            assert first["error"]["code"] == "UNRESOLVED_SHADOW"
            assert not first["markdown"]
            assert not browser.snapshot()["success"]


@pytest.mark.parametrize(
    "body",
    [
        "<div id='result'></div>",
        "<article>"
        + "Earlier information. " * 60
        + "<section id='result'></section></article>",
        "<aside id='result' aria-busy='true'>Starting</aside>",
    ],
)
def test_delayed_content_in_generic_mounts(body):
    html = (
        body
        + """<script>setTimeout(()=>{
      let node=document.getElementById('result');
      node.innerText='Reservations confirmed';node.removeAttribute('aria-busy');
    },155)</script>"""
    )
    with fixture_servers({"/delayed": html}) as origin, automatic() as browser:
        for _ in range(2):
            reply = browser.fetch(origin + "/delayed")
            assert reply["success"], reply
            assert "Reservations confirmed" in reply["markdown"]
            assert "Starting" not in reply["markdown"]


def test_unfinished_mount_is_not_published_and_next_request_recovers():
    pages = {
        "/pending": """<div id='root'></div><script>setTimeout(()=>{
            document.getElementById('root').textContent='Too late'},3000)</script>""",
        "/busy": "<main aria-busy='true'>Please wait</main>",
        "/done": "<article>Published</article>",
    }
    with fixture_servers(pages) as origin, automatic() as browser:
        for path in ("/pending", "/busy"):
            first = browser.fetch(origin + path)
            assert not first["success"], first
            assert first["error"]["code"] == "CONTENT_TIMEOUT"
            assert not first["actions"]
            assert not first["markdown"]
            assert not browser.snapshot()["success"]
        assert "Published" in browser.fetch(origin + "/done")["markdown"]


def test_dynamic_element_with_open_shadow():
    html = """<delivery-status></delivery-status><script>
        customElements.define('delivery-status',class extends HTMLElement {
          connectedCallback(){ this.attachShadow({mode:'open'}).innerHTML=
          '<p>En route</p><p hidden>Unpublished</p>'; }
        });</script>"""
    with fixture_servers({"/delivery": html}) as origin, automatic() as browser:
        first = browser.fetch(origin + "/delivery")
        assert first["success"], first
        assert "En route" in first["markdown"]
        assert "Unpublished" not in first["markdown"]


def test_mount_outlives_optional_region_budget():
    html = """<section></section><div id='board'></div>
        <script>setTimeout(()=>document.querySelector('#board').innerText='Gate open', 675)</script>"""
    with fixture_servers({"/gate": html}) as origin, automatic() as browser:
        for _ in range(2):
            result = browser.fetch(origin + "/gate")
            assert result["success"] and "Gate open" in result["markdown"]


def test_placeholder_links_wait_for_real_destinations_or_fail():
    page = """<p>Enable JavaScript to browse available workshops.</p>
        <main><a href='#'><div style='height:20px'></div></a>
        <a href='#'><div style='height:20px'></div></a></main>"""
    script = """<script>setTimeout(() => {
        for (const el of document.links) {
            el.textContent = 'Register now'; el.href = '/event';
        }
    }, 180)</script>"""
    with (
        fixture_servers({"/events": page + script, "/stuck": page}) as origin,
        automatic() as browser,
    ):
        for _ in range(2):
            first = browser.fetch(origin + "/events")
            assert first["success"], first
            assert "Register now" in first["markdown"]
            assert [item["href"] for item in first["actions"]] == [
                origin + "/event"
            ] * 2
        failed = browser.fetch(origin + "/stuck")
        assert not failed["success"] and failed["error"]["code"] == "CONTENT_TIMEOUT"
        assert not failed["markdown"] and not failed["actions"]


def test_busy_region_after_optional_poll_limit_fails():
    html = (
        "<section></section>" * 35
        + "<div aria-busy='true'>Waiting</div><script></script>"
    )
    with fixture_servers({"/busy": html}) as origin, automatic() as browser:
        failed = browser.fetch(origin + "/busy")
        assert not failed["success"] and failed["error"]["code"] == "CONTENT_TIMEOUT"


def test_hidden_and_example_closed_templates_do_not_block_open_shadow():
    html = """<div><template shadowrootmode='open'><p>Weather</p></template></div>
      <aside hidden><template shadowrootmode='closed'>Hidden</template></aside>
      <script>const sample = '<template shadowrootmode="closed"></template>'</script>"""
    with fixture_servers({"/sample": html}) as origin, automatic() as browser:
        result = browser.fetch(origin + "/sample")
        assert result["success"] and "Weather" in result["markdown"]
        assert "Hidden" not in result["markdown"]
