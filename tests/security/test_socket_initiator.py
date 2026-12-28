"""Only a live, nonopaque top document may ask the host for a socket."""

import threading
from urllib.parse import urlsplit

import pytest

from aerobrowse.errors import AeroError
from aerobrowse.fidelity import FidelityEngine
from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import fixture_servers

pytestmark = pytest.mark.browser


@pytest.fixture
def guarded_page(site, monkeypatch):
    policy = NetworkPolicy(allow_networks=("127.0.0.1/32",))
    attempts = []
    validate = policy.validate

    def record(url, *args, **kwargs):
        # An inert admission probe. No upgrade, DNS or credential is needed.
        if urlsplit(url).path == "/socket":
            attempts.append(url)
            raise AeroError("BLOCKED_DESTINATION", "Test socket")
        return validate(url, *args, **kwargs)

    monkeypatch.setattr(policy, "validate", record)
    engine = FidelityEngine(policy=policy)
    try:
        assert engine.navigate(site + "/form")["success"]
        page = engine.current_page
        url = site.replace("http:", "ws:") + "/socket"
        yield page, url, attempts
    finally:
        engine.close()


OPEN = """url => new Promise(resolve => {
    const ws = new WebSocket(url);
    ws.onclose = () => resolve('closed');
    ws.onopen = () => resolve('unexpected open');
})"""


def top_control(page, url, attempts):
    assert page.evaluate(OPEN, url) == "closed"
    assert attempts == [url.replace("ws:", "http:")]


@pytest.mark.parametrize(
    "kind", ["foreign", "same", "sandbox", "about:blank", "srcdoc"]
)
def test_denies_child_context_even_with_a_matching_url(guarded_page, site, kind):
    page, url, attempts = guarded_page
    with fixture_servers({"/child": "<p>child</p>"}) as other:
        page.evaluate(
            """([kind, src]) => new Promise(resolve => {
                const f = document.createElement('iframe');
                if (kind === 'sandbox') f.sandbox = 'allow-scripts';
                if (kind === 'srcdoc') f.srcdoc = '<p>local</p>';
                else f.src = kind === 'about:blank' ? kind : src;
                f.onload = () => resolve(true);
                document.body.append(f);
            })""",
            [kind, (other if kind == "foreign" else site) + "/child"],
        )
        (frame,) = page.main_frame.child_frames
        if kind == "sandbox":
            assert frame.url == site + "/child"
            assert frame.evaluate("self.origin") == "null"
        assert frame.evaluate(OPEN, url) == "closed"
        assert attempts == []
        top_control(page, url, attempts)


@pytest.mark.parametrize("change", ["remove", "navigate"])
def test_child_context_cannot_be_reassigned_to_top_on_teardown(guarded_page, change):
    page, url, attempts = guarded_page
    page.evaluate(
        """([url, change]) => {
            const f = document.createElement('iframe');
            document.body.append(f);
            new f.contentWindow.WebSocket(url);
            if (change === 'remove') f.remove();
            else f.srcdoc = '<p>replacement</p>';
        }""",
        [url, change],
    )
    # A successful round trip to the broker is the ordering barrier.
    top_control(page, url, attempts)


@pytest.mark.parametrize("shared", [False, True])
def test_workers_never_use_a_document_socket(guarded_page, shared):
    page, url, attempts = guarded_page
    assert (
        page.evaluate(
            """([url, shared]) => new Promise(resolve => {
            const source = 'function run(port) {const ws=new WebSocket(' + JSON.stringify(url) +
                '); ws.onclose=()=>port.postMessage("closed"); ws.onopen=()=>port.postMessage("open");}' +
                (shared ? 'onconnect=e=>run(e.ports[0]);' : 'run(self);');
            const blob = URL.createObjectURL(new Blob([source], {type:'text/javascript'}));
            const worker = shared ? new SharedWorker(blob) : new Worker(blob);
            const port = shared ? worker.port : worker;
            port.onmessage = e => {
                if (shared) port.close(); else worker.terminate();
                URL.revokeObjectURL(blob);
                resolve(e.data);
            };
        })""",
            [url, shared],
        )
        == "closed"
    )
    assert attempts == []
    top_control(page, url, attempts)


def test_main_navigation_retires_pending_socket_before_dial(site, monkeypatch):
    policy = NetworkPolicy(allow_networks=("127.0.0.1/32",))
    validate = policy.validate
    entered, release, returned = threading.Event(), threading.Event(), threading.Event()
    connects = []

    def pause(url, *args, **kwargs):
        target = validate(url, *args, **kwargs)
        if urlsplit(url).path == "/socket":
            entered.set()
            assert release.wait(10)
            returned.set()
        return target

    async def dial(*args):
        connects.append(True)
        raise ConnectionRefusedError

    monkeypatch.setattr(policy, "validate", pause)
    engine = FidelityEngine(policy=policy)
    try:
        assert engine.navigate(site + "/form")["success"]
        page = engine.current_page
        monkeypatch.setattr(page._impl_obj._loop, "sock_connect", dial)
        page.evaluate(
            "url => {window.pending = new WebSocket(url)}",
            site.replace("http:", "ws:") + "/socket",
        )
        for _ in range(100):
            if entered.is_set():
                break
            page.wait_for_timeout(20)
        assert entered.is_set()
        assert engine.navigate(site + "/replacement")["success"]
        release.set()
        assert returned.wait(3)
        page.evaluate("() => true")
        assert not engine._websockets.tasks
        assert not connects
    finally:
        release.set()
        engine.close()


def test_unrelated_frame_navigation_preserves_top_connection():
    from websockets.sync.server import serve

    def respond(connection, request):
        if request.headers.get("Upgrade", "").lower() != "websocket":
            return connection.respond(200, "<h1>Socket fixture</h1>")

    def echo(connection):
        for message in connection:
            connection.send(message)

    with serve(echo, "127.0.0.1", 0, process_request=respond) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        engine = FidelityEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
        try:
            origin = f"http://127.0.0.1:{server.socket.getsockname()[1]}"
            assert engine.navigate(origin)["success"]
            page = engine.current_page
            assert page.evaluate(
                """url => new Promise(resolve => {
                window.ws = new WebSocket(url);
                ws.onopen = () => resolve(true);
                ws.onclose = () => resolve(false);
            })""",
                origin.replace("http:", "ws:") + "/echo",
            )
            page.evaluate("""() => new Promise(resolve => {
                const child = document.createElement('iframe');
                child.srcdoc = '<p>frame</p>';
                child.onload = () => resolve(true);
                document.body.append(child);
            })""")
            page.main_frame.child_frames[0].goto(origin + "/child")
            assert (
                page.evaluate("""() => new Promise(resolve => {
                if (ws.readyState !== 1) return resolve('closed');
                ws.onmessage = event => resolve(event.data);
                ws.onclose = () => resolve('closed');
                ws.send('still open');
            })""")
                == "still open"
            )
        finally:
            engine.close()
            server.shutdown()
            thread.join(3)
