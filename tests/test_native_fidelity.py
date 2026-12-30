"""Real native CDP/controller/browser regressions; no Python browser delegation."""

import json
import os
import select
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock, Thread
from unittest.mock import Mock

import psutil
import pytest
from playwright.sync_api import sync_playwright

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(sys.platform != "linux", reason="native Linux namespace"),
]


@pytest.fixture
def native_allow_networks(monkeypatch, request):
    """Keep native network exceptions local to the test that needs them."""
    networks = getattr(request, "param", None)
    if networks:
        monkeypatch.setenv("AEROBROWSE_NATIVE_ALLOW_NETWORKS", networks)
    else:
        monkeypatch.delenv("AEROBROWSE_NATIVE_ALLOW_NETWORKS", raising=False)


@pytest.fixture
def native(native_allow_networks):
    binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
    if not binary and os.environ.get("AEROBROWSE_NATIVE_REQUIRED") == "1":
        pytest.fail("required compiled native executable is missing")
    if not binary:
        pytest.skip("native browser job supplies compiled executable")
    with sync_playwright() as playwright:
        browser = os.environ.get(
            "AEROBROWSE_TEST_CHROMIUM", playwright.chromium.executable_path
        )
    process = subprocess.Popen(
        [binary, "native-session"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={
            **os.environ,
            "AEROBROWSE_CHROMIUM": browser,
            "AEROBROWSE_NATIVE_ALLOW_NETWORKS": os.environ.get(
                "AEROBROWSE_NATIVE_ALLOW_NETWORKS", "127.0.0.1/32"
            ),
        },
    )

    class Client:
        serial = 0

        def call(self, operation, **arguments):
            self.serial += 1
            process.stdin.write(
                json.dumps({"id": self.serial, "operation": operation, **arguments})
                + "\n"
            )
            process.stdin.flush()
            ready, _, _ = select.select([process.stdout], [], [], 40)
            assert ready, "native operation exceeded its bounded reply deadline"
            line = process.stdout.readline()
            assert line, (
                process.poll(),
                process.stderr.read() if process.poll() is not None else "closed",
            )
            result = json.loads(line)
            assert result["id"] == self.serial
            return result

        def action(self, page, label, operation, **arguments):
            target = next(a for a in page["actions"] if a["label"] == label)
            return self.call(
                operation,
                action_id=target["id"],
                generation=page["generation"],
                **arguments,
            )

    client = Client()
    client.process = process
    yield client
    if process.poll() is None:
        process.stdin.close()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
            pytest.fail("native session did not clean up on EOF")


def test_native_worker_termination_preserves_browser_session(native, site):
    assert native.call("navigate", url=site + "/form")["success"]
    result = native.call(
        "evaluate",
        expression="""(()=>{
            globalThis.workerCycles=0;
            const script=URL.createObjectURL(new Blob([
                "postMessage('ready');fetch('/form').catch(()=>null)"
            ],{type:'text/javascript'}));
            const cycle=()=>{
                const worker=new Worker(script);
                worker.onmessage=()=>{
                    worker.terminate();
                    if(++workerCycles<40)setTimeout(cycle,0);
                    else URL.revokeObjectURL(script);
                };
            };
            cycle();return true;
        })()""",
    )
    assert result["success"], result
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        result = native.call("evaluate", expression="globalThis.workerCycles")
        assert result["success"], result
        if result["value"] == 40:
            break
        time.sleep(0.05)
    assert result["value"] == 40, result
    assert native.call("evaluate", expression="6*7")["value"] == 42


def test_native_first_response_waits_for_child(native, site):
    first = native.call("navigate", url=site + "/pending-frame")
    assert first["success"] and "Save" in first["markdown"], first
    assert "Offscreen draft" not in str(first)
    clicked = native.action(first, "Save", "click")
    assert clicked["success"] and "Saved" in clicked["markdown"]


def test_native_first_response_waits_for_content(native):
    from benchmarks.compatibility.fixtures import fixture_servers

    with fixture_servers() as base:
        for variant in ("ssr", "csr"):
            first = native.call("navigate", url=base + "/lazy-" + variant)
            assert first["success"] and "Late balance 84" in first["markdown"], first
            assert [a["href"] for a in first["actions"]] == [base + "/late-report"]
            assert "HIDDEN_SECRET" not in str(first)


@pytest.mark.parametrize("variant", ["ssr", "csr"])
def test_native_first_response_preserves_structured_tables(native, variant):
    from benchmarks.compatibility.fixtures import cases, fixture_servers
    from benchmarks.compatibility.native import scored

    case = next(case for case in cases() if case["id"] == "tables-" + variant)
    with fixture_servers() as base:
        page = native.call("navigate", url=base + "/tables-" + variant)
        assert page["success"], page
        assert scored(case, page, base)["passed"], page
        assert page["tables"][0]["rows"][3][1]["text"] == "7"
        assert page["tables"][1]["parent_table"] == 0
        assert native.call("close")["success"]


def test_native_nested_snapshot_and_action_identity(native):
    from benchmarks.compatibility.fixtures import fixture_servers

    with fixture_servers() as base:
        snapshot = native.call("navigate", url=base + "/shadow-ssr")
        assert snapshot["success"], snapshot
        assert "Shadow balance 73" in snapshot["markdown"]
        assert "HIDDEN_SECRET" not in str(snapshot)
        target = next(a for a in snapshot["actions"] if a["label"] == "Shadow update")
        updated = native.call(
            "click", action_id=target["id"], generation=snapshot["generation"]
        )
        assert updated["success"] and "Shadow updated" in updated["markdown"]
        target = next(a for a in updated["actions"] if a["label"] == "Shadow updated")
        assert native.call(
            "evaluate",
            expression="(() => {document.querySelector('#shadow-host').shadowRoot.querySelector('button').setAttribute('data-mutation','1');return true})()",
        )["success"]
        stale = native.call(
            "click", action_id=target["id"], generation=updated["generation"]
        )
        assert stale["error"]["code"] == "STALE_ACTION_ID"
        assert native.call("navigate", url=base + "/same-frame-ssr")["success"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            frame = native.call("snapshot")
            if "Frame balance 42" in frame.get("markdown", ""):
                break
            time.sleep(0.05)
        assert "Frame balance 42" in frame["markdown"]
        assert any(
            a["label"] == "Frame report" and a["href"] == base + "/report"
            for a in frame["actions"]
        )
        cross = native.call("navigate", url=base + "/cross-frame-ssr")
        assert "Embedded content inaccessible" in cross["markdown"]
        assert "CROSS_ORIGIN_SECRET" not in str(cross)


@pytest.mark.parametrize("socket_context", ["page", "worker", "shared_worker"])
@pytest.mark.parametrize("subprotocols", [[], ["aero.test"]])
def test_native_websocket_remains_network_isolated(
    native, site, socket_context, subprotocols
):
    """Unsupported upgrades cannot open host sockets, even to an approved CIDR."""
    from websockets.sync.client import connect
    from websockets.sync.server import serve

    received = []

    def echo(connection):
        received.append(connection.request.path)
        for message in connection:
            connection.send(message)

    server = serve(
        echo,
        "127.0.0.1",
        0,
        subprotocols=["aero.test"],
        select_subprotocol=lambda connection, offered: offered[0] if offered else None,
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"ws://127.0.0.1:{server.socket.getsockname()[1]}/canary"
    try:
        with connect(
            url, proxy=None, open_timeout=2, subprotocols=subprotocols or None
        ) as positive:
            assert positive.subprotocol == (subprotocols[0] if subprotocols else None)
            positive.send("positive-control")
            assert positive.recv(timeout=2) == "positive-control"
        assert received == ["/canary"]
        received.clear()

        assert native.call("navigate", url=site + "/form")["success"]
        socket_script = (
            f"const socket=new WebSocket({json.dumps(url)},"
            f"{json.dumps(subprotocols)});"
            "socket.onerror=()=>{};"
        )
        if socket_context == "page":
            expression = (
                "(()=>{globalThis.websocketClosed=false;"
                + socket_script
                + "socket.onclose=()=>globalThis.websocketClosed=true;return true})()"
            )
        else:
            socket_script += "socket.onclose=()=>postMessage('closed');"
            if socket_context == "shared_worker":
                socket_script = (
                    "onconnect=event=>{const port=event.ports[0];"
                    + socket_script.replace(
                        "postMessage('closed')", "port.postMessage('closed')"
                    )
                    + "};"
                )
            constructor = (
                "SharedWorker" if socket_context == "shared_worker" else "Worker"
            )
            source = json.dumps(socket_script)
            receiver = (
                "websocketWorker.port"
                if socket_context == "shared_worker"
                else "websocketWorker"
            )
            expression = (
                "(()=>{globalThis.websocketClosed=false;"
                f"globalThis.websocketScript=URL.createObjectURL(new Blob([{source}],"
                "{type:'text/javascript'}));"
                f"globalThis.websocketWorker=new {constructor}(websocketScript);"
                f"{receiver}.onmessage=event=>globalThis.websocketClosed=event.data==='closed';"
                "return true})()"
            )
        result = native.call("evaluate", expression=expression)
        assert result["success"], result
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            result = native.call("evaluate", expression="globalThis.websocketClosed")
            assert result["success"], result
            if result["value"]:
                break
            time.sleep(0.05)
        assert result["value"] is True, result
        assert received == []
        if socket_context != "page":
            cleanup = (
                "websocketWorker.port.close()"
                if socket_context == "shared_worker"
                else "websocketWorker.terminate()"
            )
            assert native.call(
                "evaluate",
                expression=f"(()=>{{{cleanup};URL.revokeObjectURL(websocketScript);return true}})()",
            )["success"]
        assert native.call("evaluate", expression="6*7")["value"] == 42
    finally:
        server.shutdown()
        thread.join(timeout=2)


def test_native_navigation_exact_actions_and_injection(native, site):
    page = native.call("navigate", url=site + "/form")
    assert page["success"], page
    original = page
    value = '";globalThis.injected=true;// 世界'
    page = native.action(page, "Name", "fill", value=value)
    assert page["success"], page
    stale = native.action(original, "Name", "fill", value="wrong")
    assert stale["error"]["code"] == "STALE_ACTION_ID"
    page = native.action(page, "Choice", "select", value="b")
    assert page["success"], page
    page = native.action(page, "Agree", "check", value=True)
    assert page["success"]
    assert next(a for a in page["actions"] if a["label"] == "Agree")["checked"]
    page = native.action(page, "Update", "click")
    assert page["success"] and "Changed by JavaScript" in page["markdown"], page
    assert value not in json.dumps(page)
    screenshot = native.call("screenshot")
    assert screenshot["success"] and screenshot["mime_type"] == "image/png"


def test_native_blocks_redirect_and_private_destination(native, site):
    for url in [
        "http://127.0.0.2",
        "http://169.254.169.254",
        "http://[::1]",
        site + "/redirect",
    ]:
        result = native.call("navigate", url=url)
        assert not result["success"], result
        assert result["error"]["code"] == "BLOCKED_DESTINATION", result


def test_native_page_tools_roundtrip_and_current_origin_scope(native, site):
    import base64

    page = native.call("navigate", url=site + "/form")
    assert page["success"], page
    assert native.call("evaluate", expression="6*7")["value"] == 42
    assert (
        native.call("evaluate", expression="document.title")["value"] == "Form fixture"
    )
    for area in ("local", "session"):
        assert native.call(
            "storage", area=area, action="set", key='key"世界', value="stored"
        )["success"]
        assert native.call("storage", area=area)["value"] == {'key"世界': "stored"}
        assert native.call("storage", area=area, action="remove", key='key"世界')[
            "success"
        ]
        assert native.call("storage", area=area)["value"] == {}
    assert native.call("cookies", action="set", name="native", value="cookie")[
        "success"
    ]
    assert native.call("cookies", name="native")["cookies"][0]["value"] == "cookie"
    assert native.call("cookies", action="clear", name="native")["cookies"] == []
    assert native.call("cookies", name="native")["cookies"] == []
    pdf = native.call("pdf")
    assert pdf["success"] and pdf["mime_type"] == "application/pdf", pdf
    assert base64.b64decode(pdf["data"]).startswith(b"%PDF-")
    assert native.call("storage", action="set", key="origin", value="private")[
        "success"
    ]
    assert (
        native.call("navigate", url=site.replace("127.0.0.1", "localhost") + "/form")[
            "error"
        ]["code"]
        == "BLOCKED_DESTINATION"
    )
    assert native.call("close")["success"]
    assert native.call("navigate", url=site + "/form")["success"]
    assert native.call("storage")["value"] == {}
    assert native.call("cookies")["cookies"] == []


@pytest.mark.parametrize("native_allow_networks", ["127.0.0.0/8"], indirect=True)
def test_native_authenticated_form_session_cookie_scope_and_redaction(
    native, native_allow_networks
):
    credential = "native-fixture-password"
    session_secret = "native-fixture-session-secret"
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            cookies = self.headers.get("Cookie", "")
            received.append((self.server.server_address[0], self.path, cookies))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            if self.path == "/logout":
                self.send_header("Set-Cookie", "session=; Max-Age=0; HttpOnly; Path=/")
            self.end_headers()
            if self.path == "/login":
                self.wfile.write(
                    b'<h1>Sign in</h1><form method="post" action="/login">'
                    b'<label>Password<input type="password" name="password"></label>'
                    b'<button type="submit">Sign in</button></form>'
                )
            elif self.path == "/account" and f"session={session_secret}" in cookies:
                self.wfile.write(b"<h1>Authenticated account</h1>")
            else:
                self.wfile.write(b"<h1>Public page</h1>")

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if body != f"password={credential}".encode():
                self.send_error(403)
                return
            self.send_response(303)
            self.send_header("Location", "/account")
            self.send_header(
                "Set-Cookie",
                f"session={session_secret}; HttpOnly; SameSite=Strict; Path=/",
            )
            self.send_header("Set-Cookie", "private=path-scoped; Path=/private")
            self.send_header(
                "Set-Cookie", "foreign=must-not-exist; Domain=127.0.0.2; Path=/"
            )
            self.end_headers()

        def log_message(self, *args):
            pass

    servers = [
        ThreadingHTTPServer((host, 0), Handler) for host in ("127.0.0.1", "127.0.0.2")
    ]
    threads = [Thread(target=server.serve_forever, daemon=True) for server in servers]
    for thread in threads:
        thread.start()
    primary, foreign = [
        f"http://{server.server_address[0]}:{server.server_port}" for server in servers
    ]
    try:
        page = native.call("navigate", url=primary + "/login")
        assert page["success"], page
        filled = native.action(page, "Password", "fill", value=credential)
        assert filled["success"], filled
        assert credential not in json.dumps(filled)
        submit = native.action(filled, "Sign in", "click")
        assert submit["success"] and submit["url"] == primary + "/account", submit
        assert "Authenticated account" in submit["markdown"]
        assert session_secret not in json.dumps(submit)

        private = native.call("navigate", url=primary + "/private/details")
        assert private["success"], private
        private_cookie = next(
            cookies
            for host, path, cookies in reversed(received)
            if host == "127.0.0.1" and path == "/private/details"
        )
        assert "private=path-scoped" in private_cookie
        assert f"session={session_secret}" in private_cookie

        public = native.call("navigate", url=primary + "/public")
        assert public["success"], public
        public_cookie = next(
            cookies
            for host, path, cookies in reversed(received)
            if host == "127.0.0.1" and path == "/public"
        )
        assert "private=" not in public_cookie

        foreign_page = native.call("navigate", url=foreign + "/account")
        assert foreign_page["success"], foreign_page
        assert "Authenticated account" not in foreign_page["markdown"]
        foreign_cookies = [
            cookies for host, _, cookies in received if host == "127.0.0.2"
        ]
        assert foreign_cookies and all(not cookies for cookies in foreign_cookies)

        returned = native.call("navigate", url=primary + "/account")
        assert "Authenticated account" in returned["markdown"]
        logged_out = native.call("navigate", url=primary + "/logout")
        assert logged_out["success"], logged_out
        after_logout = native.call("navigate", url=primary + "/account")
        assert after_logout["success"], after_logout
        assert "Authenticated account" not in after_logout["markdown"]
        assert credential not in json.dumps(after_logout)
        assert session_secret not in json.dumps(after_logout)
    finally:
        native.call("close")
        for server in servers:
            server.shutdown()
            server.server_close()
        for thread in threads:
            thread.join(timeout=3)


def test_native_evaluation_bounds_timeout_and_stale_actions(native, site):
    page = native.call("navigate", url=site + "/form")
    assert page["success"], page
    for expression, code in (
        ("undefined", "UNSUPPORTED_RESULT"),
        ("Promise.resolve(1)", "UNSUPPORTED_RESULT"),
        ("'x'.repeat(1000001)", "RESPONSE_TOO_LARGE"),
        ("(()=>{throw new Error('PRIVATE_ERROR')})()", "EVALUATION_FAILED"),
        ("(()=>{while(true){}})()", "EVALUATION_TIMEOUT"),
    ):
        result = native.call("evaluate", expression=expression, timeout_ms=50)
        assert result["error"]["code"] == code, result
        assert "PRIVATE_ERROR" not in str(result)
        assert native.call("evaluate", expression="42")["value"] == 42
    stale = native.action(page, "Update", "click")
    assert stale["error"]["code"] == "STALE_ACTION_ID"
    assert native.call("snapshot")["success"]
    for operation, args in (
        ("pdf", {"landscape": "yes"}),
        ("storage", {"area": "other"}),
        ("storage", {"action": "set", "key": "x"}),
        ("cookies", {"action": "set", "name": "x", "value": "bad;value"}),
        ("cookies", {"action": "set", "name": "bad name", "value": "x"}),
    ):
        assert native.call(operation, **args)["error"]["code"] == "INVALID_ARGUMENT"


def test_native_compact_content_and_action_identity(native, site):
    page = native.call("navigate", url=site + "/form", compact=True)
    assert page["success"] and page["output_format"] == "compact", page
    assert "element_type" not in page["actions"][0]
    assert "generation" not in page["actions"][0]
    changed = native.action(page, "Update", "click", compact=True)
    assert changed["success"] and "Changed by JavaScript" in changed["markdown"]
    full = native.call("snapshot")
    assert full["markdown"] == changed["markdown"]
    assert [a["label"] for a in full["actions"]] == [
        a["label"] for a in changed["actions"]
    ]
    assert native.call("snapshot", compact="yes")["error"]["code"] == "INVALID_ARGUMENT"


def test_native_mount_network_boundary_and_cleanup(native, site):
    page = native.call("navigate", url=site + "/form")
    assert page["success"], page
    controller = psutil.Process(native.process.pid)
    children = controller.children(recursive=True)
    chromium = [
        p
        for p in children
        if "chrome" in p.name().lower() or "chromium" in p.name().lower()
    ]
    assert chromium
    host_net = os.readlink("/proc/self/ns/net")
    for child in chromium:
        root = Path("/proc") / str(child.pid)
        assert os.readlink(root / "ns/net") != host_net
        assert not (root / "root/tmp").exists()
        assert (root / "root/workspace/tmp").is_dir()
        assert not (root / "root/etc/shadow").exists()
    assert native.call("close")["success"]
    deadline = time.monotonic() + 5
    while controller.children(recursive=True) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not controller.children(recursive=True)


@pytest.fixture
def native_site():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/loop"):
                self.send_response(302)
                self.send_header("Location", "/loop")
                self.end_headers()
                return
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/form")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"""<html><head><title>Native</title></head><body>
            <label>Name<input id=name></label><button onclick="document.querySelector('#result').textContent=window.injected?'INJECTED':document.querySelector('#name').value">Read</button><p id=result>Initial</p>
            <button onclick="document.querySelector('#name').outerHTML='<label>Replacement<input></label>'">Replace</button>
            <script>setTimeout(()=>{const button=document.createElement('button');button.textContent='Late';document.body.append(button)},5000)</script>
            </body></html>""")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)


def test_native_values_are_data_and_dynamic_nodes_invalidate(native, native_site):
    page = native.call("navigate", url=native_site + "/form")
    assert page["success"], page
    payload = '";window.injected=true;// 世界'
    page = native.action(page, "Name", "fill", value=payload)
    assert page["success"], page
    page = native.action(page, "Read", "click")
    assert page["success"] and payload in page["markdown"]
    assert "INJECTED" not in page["markdown"]
    assert native.call(
        "evaluate",
        expression="(()=>{document.querySelectorAll('button').forEach(b=>{if(b.textContent==='Late')b.remove()});setTimeout(()=>{const b=document.createElement('button');b.textContent='Late';document.body.append(b)},200);return true})()",
    )["success"]
    page = native.call("snapshot", compact=True)
    before = page
    time.sleep(0.7)
    stale = native.action(before, "Name", "fill", value="wrong")
    assert stale["error"]["code"] == "STALE_ACTION_ID", stale
    page = native.call("snapshot")
    assert any(a["label"] == "Late" for a in page["actions"])
    original = page
    page = native.action(page, "Replace", "click")
    assert page["success"]
    assert (
        native.action(original, "Name", "fill", value="wrong")["error"]["code"]
        == "STALE_ACTION_ID"
    )


def test_native_keyboard_edit_rejects_non_text_target(native, site):
    page = native.call("navigate", url=site + "/form")
    assert page["success"], page
    page = native.action(page, "Name", "fill", value="unchanged")
    target = next(action for action in page["actions"] if action["label"] == "Update")
    result = native.call(
        "press",
        action_id=target["id"],
        generation=page["generation"],
        value="x",
    )
    assert result["error"]["code"] == "ACTION_TYPE_MISMATCH", result


def test_native_valid_redirect_and_loop_limit(native, native_site):
    page = native.call("navigate", url=native_site + "/redirect")
    assert page["success"] and page["url"].endswith("/form"), page
    result = native.call("navigate", url=native_site + "/loop")
    assert result["error"]["code"] == "TOO_MANY_REDIRECTS", result


def _live_children(children):
    alive = []
    for child in children:
        try:
            if child.is_running() and child.status() != psutil.STATUS_ZOMBIE:
                alive.append(child)
        except psutil.NoSuchProcess:
            # A child can exit between the identity check and the status read.
            continue
    return alive


def test_child_exit_during_status_read_keeps_other_live_children():
    exiting = Mock(spec=psutil.Process)
    exiting.is_running.return_value = True
    exiting.status.side_effect = psutil.NoSuchProcess(123)
    live = psutil.Process()
    assert _live_children([exiting, live]) == [live]
    exiting.status.side_effect = psutil.AccessDenied(123)
    with pytest.raises(psutil.AccessDenied):
        _live_children([exiting])


def test_native_controller_death_reaps_browser(native, site):
    page = native.call("navigate", url=site + "/form")
    assert page["success"], page
    children = psutil.Process(native.process.pid).children(recursive=True)
    assert children
    groups = {
        line.split(":", 2)[2].strip()
        for child in children
        for line in Path(f"/proc/{child.pid}/cgroup").read_text().splitlines()
        if "aero-native-" in line
    }
    assert len(groups) == 1
    native.process.kill()
    native.process.wait(timeout=5)
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        alive = _live_children(children)
        if not alive:
            break
        time.sleep(0.05)
    assert not alive, [(p.pid, p.name()) for p in alive]
    for group in groups:
        path = Path("/sys/fs/cgroup") / group.lstrip("/")
        while path.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not path.exists(), "native cgroup leaked after controller death"


def test_native_tabs_history_and_discovery_wait(native, native_site):
    first = native.call("navigate", url=native_site + "/form")
    assert first["success"], first
    waited = native.call("wait", name="Late", role="button", timeout_ms=7000)
    assert waited["success"] and waited["wait"]["matched_action_ids"], waited
    second = native.call("navigate", url=native_site + "/other")
    assert second["success"], second
    back = native.call("back")
    assert back["success"] and back["url"].endswith("/form"), back
    forward = native.call("forward")
    assert forward["success"] and forward["url"].endswith("/other"), forward
    tab = native.call("new_tab", url=native_site + "/form")
    assert tab["success"] and tab["tab_id"] != first["tab_id"], tab
    listing = native.call("tabs")
    assert listing["success"] and len(listing["tabs"]) == 2
    switched = native.call("switch_tab", tab_id=first["tab_id"])
    assert switched["success"] and switched["url"].endswith("/other"), switched
    closed = native.call("close_tab", tab_id=tab["tab_id"])
    assert closed["success"]
    assert len(native.call("tabs")["tabs"]) == 1
    refreshed = native.call("reload")
    assert refreshed["success"] and refreshed["url"].endswith("/other"), refreshed
    assert (
        native.call("switch_tab", tab_id="foreign")["error"]["code"] == "TAB_NOT_FOUND"
    )


@pytest.mark.parametrize("status", [404, 429, 503])
def test_native_document_http_errors_are_not_navigation_success(native, status):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(status)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<title>Unavailable</title><h1>Error page</h1>")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = native.call("navigate", url=f"http://127.0.0.1:{server.server_port}/")
        assert result.get("success") is False, result
        assert result["error"]["code"] == "HTTP_ERROR", result
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize("native_allow_networks", ["127.0.0.0/8"], indirect=True)
def test_native_loads_large_set_of_parallel_subresources(native, native_allow_networks):
    request_count = 180
    host_count = 48

    class Handler(BaseHTTPRequestHandler):
        asset_hits = 0
        lock = Lock()

        def do_GET(self):
            if self.path == "/":
                body = (
                    "<!doctype html><title>Resource storm</title>"
                    "<h1>All resources loaded</h1>"
                    + "".join(
                        f'<script defer src="http://127.0.0.{2 + index % host_count}:'
                        f'{server.server_port}/asset-{index}.js"></script>'
                        for index in range(request_count)
                    )
                ).encode()
                content_type = "text/html; charset=utf-8"
            elif self.path.startswith("/asset-"):
                with self.lock:
                    type(self).asset_hits += 1
                body = b"globalThis.loadedAssets=(globalThis.loadedAssets||0)+1;"
                content_type = "application/javascript"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    class ResourceServer(ThreadingHTTPServer):
        request_queue_size = request_count

    server = ResourceServer(("0.0.0.0", 0), Handler)
    server.daemon_threads = True
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/"
        page = native.call("navigate", url=url)
        assert page["success"], page
        assert "All resources loaded" in page["markdown"]
        loaded = native.call(
            "evaluate",
            expression="JSON.stringify({count:globalThis.loadedAssets||0})",
        )
        loaded_count = (
            json.loads(loaded["value"])["count"] if loaded["success"] else None
        )
        assert loaded_count == request_count, {
            "evaluation": loaded,
            "served_requests": Handler.asset_hits,
            "expected_requests": request_count,
        }
        assert Handler.asset_hits == request_count, {
            "served_requests": Handler.asset_hits,
            "expected_requests": request_count,
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_native_subresource_error_preserves_page_and_http_failure_recovers(native):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/missing.js" or self.path == "/unavailable":
                self.send_response(503)
                self.end_headers()
                self.wfile.write(b"Unavailable")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(
                b'<title>Good</title><h1>Available</h1><script src="/missing.js"></script>'
            )

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        page = native.call("navigate", url=url + "/good")
        assert page["success"] and "Available" in page["markdown"], page
        failed = native.call("navigate", url=url + "/unavailable")
        assert failed["error"]["code"] == "HTTP_ERROR", failed
        page = native.call("navigate", url=url + "/good")
        assert page["success"] and "Available" in page["markdown"], page
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_native_retired_subresource_does_not_break_http_recovery(native):
    release, finished = Event(), Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status, mime = 200, "text/html"
            if self.path == "/first":
                body = b"<h1>First</h1>"
            elif self.path == "/slow":
                if not release.wait(10):
                    return
                mime, body = "image/png", b"old image"
            elif self.path == "/unavailable":
                status, body = 503, b'<link rel="icon" href="/slow">Unavailable'
            elif self.path == "/recovered":
                body = b'<h1>Recovered</h1><script src="/ready.js"></script>'
            elif self.path == "/ready.js":
                # The new document has committed. Complete the old interception
                # while the broker is still serving the new document.
                release.set()
                if not finished.wait(5):
                    return
                mime, body = "text/javascript", b"document.body.append('Ready')"
            else:
                status, body = 204, b""
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            if self.path == "/slow":
                finished.set()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        first = native.call("navigate", url=url + "/first")
        assert first["success"], first
        failed = native.call("navigate", url=url + "/unavailable")
        assert failed["error"]["code"] == "HTTP_ERROR", failed
        page = native.call("navigate", url=url + "/recovered")
        assert page["success"] and "Recovered" in page["markdown"], page
        assert finished.is_set() and "Ready" in page["markdown"], page
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
