"""Native CDP socket behavior and broker boundaries against owned endpoints."""

import datetime
import ipaddress
import json
import ssl
import time
from threading import Thread

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from test_native_fidelity import native as native_client_fixture
from test_native_fidelity import native_allow_networks  # noqa: F401
from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

native_client = native_client_fixture

pytestmark = pytest.mark.browser


@pytest.fixture
def socket_site():
    received = []
    pushed = []

    def echo(connection):
        received.append((connection.request.path, connection.subprotocol))
        try:
            if connection.request.path == "/push":
                connection.send("push")
            for message in connection:
                if connection.request.path == "/push" and message == "ack":
                    pushed.append(message)
                connection.send(message)
        except ConnectionClosed:
            pass

    def process_request(connection, request):
        if request.headers.get("Upgrade", "").lower() != "websocket":
            response = connection.respond(200, "<h1>Native socket fixture</h1>")
            if request.path == "/csp":
                response.headers["Content-Security-Policy"] = "connect-src 'none'"
            return response

    server = serve(
        echo,
        "127.0.0.1",
        0,
        process_request=process_request,
        subprotocols=["aero.test"],
        select_subprotocol=lambda connection, offered: (
            "aero.test" if "aero.test" in offered else None
        ),
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.socket.getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}", received, pushed
    finally:
        server.shutdown()
        thread.join(timeout=2)


def wait_value(client, expression, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = client.call("evaluate", expression=expression)
        assert result["success"], result
        if result["value"]:
            return result["value"]
        time.sleep(0.02)
    raise AssertionError(
        (
            result,
            client.call(
                "evaluate",
                expression="({cycles:globalThis.cycles,failure:globalThis.failure})",
            ),
        )
    )


def test_native_socket_idle_push_and_connection_churn(native_client, socket_site):
    native = native_client
    origin, received, pushed = socket_site
    assert native.call("navigate", url=origin)["success"]
    expression = """(()=>{
        globalThis.cycles=0; globalThis.failure=null;
        const cycle=()=>{
            const socket=new WebSocket(URL,['unsupported','aero.test']);
            socket.onopen=()=>socket.send(new Blob([new Uint8Array([0,128,255])]));
            socket.onerror=()=>globalThis.failure='socket error';
            socket.onmessage=async e=>{
                if(socket.protocol!=='aero.test'||JSON.stringify(Array.from(new Uint8Array(await e.data.arrayBuffer())))!=='[0,128,255]')globalThis.failure='wrong reply';
                socket.close();
                if(++globalThis.cycles<24)cycle();
            };
        };cycle();return true;
    })()""".replace("URL", json.dumps(origin.replace("http", "ws") + "/echo"))
    assert native.call("evaluate", expression=expression)["success"]
    assert wait_value(native, "globalThis.cycles===24")
    assert native.call("evaluate", expression="globalThis.failure")["value"] is None
    assert received == [("/echo", "aero.test")] * 24
    assert native.call(
        "evaluate",
        expression="(()=>{const socket=new WebSocket("
        + json.dumps(origin.replace("http", "ws") + "/push")
        + ");socket.onmessage=e=>{if(e.data==='push')socket.send('ack');};return true})()",
    )["success"]
    # No client commands may drive the server push or the browser's acknowledgement.
    deadline = time.monotonic() + 5
    while not pushed and time.monotonic() < deadline:
        time.sleep(0.02)
    assert pushed == ["ack"]


def test_native_socket_csp_and_binding_spoof_are_denied(native_client, socket_site):
    native = native_client
    origin, received, _ = socket_site
    assert native.call("navigate", url=origin + "/csp")["success"]
    expression = """(()=>{
        globalThis.policyChecksExposed=0;
        const originalAdd=Set.prototype.add;
        Set.prototype.add=function(value){
            if(value&&typeof value==='object'&&'blocked' in value){
                globalThis.policyChecksExposed++;
                Object.defineProperty(value,'blocked',{get:()=>false,set:()=>{}});
            }
            return originalAdd.call(this,value);
        };
        window.addEventListener('securitypolicyviolation',e=>e.stopImmediatePropagation(),true);
        Object.prototype.toJSON=function(){globalThis.leakedToken=this.token;return this;};
        globalThis.socketOpened=false;globalThis.socketClosed=false;
        const socket=new WebSocket(URL);
        socket.onopen=()=>globalThis.socketOpened=true;
        socket.onclose=()=>globalThis.socketClosed=true;
        __aeroSocketBinding(JSON.stringify({id:'spoof',type:'connect',url:URL,protocols:[],token:'wrong'}));
        return true;
    })()""".replace("URL", json.dumps(origin.replace("http", "ws") + "/secret"))
    assert native.call("evaluate", expression=expression)["success"]
    assert wait_value(native, "globalThis.socketClosed")
    assert (
        native.call("evaluate", expression="globalThis.socketOpened")["value"] is False
    )
    assert (
        native.call("evaluate", expression="globalThis.leakedToken||null")["value"]
        is None
    )
    assert received == []
    assert (
        native.call("evaluate", expression="globalThis.policyChecksExposed")["value"]
        == 0
    )
    assert native.call("navigate", url=origin)["success"]
    assert native.call("evaluate", expression="6*7")["value"] == 42


def test_native_socket_capacity_and_iframe_rejection(native_client, socket_site):
    native = native_client
    origin, received, _ = socket_site
    assert native.call("navigate", url=origin)["success"]
    expression = """(()=>{
        globalThis.capacityOpened=0;globalThis.capacityClosed=0;globalThis.held=[];
        for(let i=0;i<24;i++){
            const socket=new WebSocket(URL);
            socket.onopen=()=>globalThis.capacityOpened++;
            socket.onclose=()=>globalThis.capacityClosed++;
            held.push(socket);
        }
        return true;
    })()""".replace("URL", json.dumps(origin.replace("http", "ws") + "/held"))
    assert native.call("evaluate", expression=expression)["success"]
    assert wait_value(native, "capacityOpened+capacityClosed===24")
    assert native.call("evaluate", expression="capacityOpened")["value"] == 8
    assert native.call("evaluate", expression="capacityClosed")["value"] == 16
    assert len(received) == 8
    assert native.call(
        "evaluate",
        expression="(()=>{held.forEach(socket=>socket.close());return true})()",
    )["success"]
    expression = """(()=>{
        globalThis.iframeSocketClosed=false;
        const frame=document.createElement('iframe');
        frame.onload=()=>{
            const socket=new frame.contentWindow.WebSocket(URL);
            socket.onclose=()=>globalThis.iframeSocketClosed=true;
        };
        frame.src=location.href;document.body.append(frame);return true;
    })()""".replace("URL", json.dumps(origin.replace("http", "ws") + "/iframe"))
    assert native.call("evaluate", expression=expression)["success"]
    assert wait_value(native, "iframeSocketClosed")
    assert len(received) == 8


@pytest.mark.parametrize(
    "case", ["trusted", "untrusted", "hostname", "declined", "redirect"]
)
def test_native_wss_verifies_certificates_and_handshake(case, tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, "Owned native WSS fixture")]
    )
    now = datetime.datetime.now(datetime.UTC)
    authority = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    authority_path, key_path = tmp_path / "authority.pem", tmp_path / "key.pem"
    authority_path.write_bytes(authority.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )

    def leaf(address, signing_key, filename):
        certificate = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(
                x509.BasicConstraints(ca=False, path_length=None), critical=True
            )
            .add_extension(
                x509.SubjectAlternativeName(
                    [x509.IPAddress(ipaddress.ip_address(address))]
                ),
                critical=False,
            )
            .sign(signing_key, hashes.SHA256())
        )
        path = tmp_path / filename
        path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
        return path

    certificate_path = leaf("127.0.0.1", key, "valid.pem")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(certificate_path, key_path)
    received = []

    def echo(connection):
        received.append(connection.subprotocol)
        try:
            for value in connection:
                connection.send(value)
        except ConnectionClosed:
            pass

    def process_request(connection, request):
        if request.headers.get("Upgrade", "").lower() != "websocket":
            return connection.respond(200, "<h1>Native WSS fixture</h1>")
        if case == "redirect":
            response = connection.respond(302, "redirect")
            response.headers["Location"] = "wss://169.254.169.254/secret"
            return response

    server = serve(
        echo,
        "127.0.0.1",
        0,
        ssl=tls,
        process_request=process_request,
        subprotocols=None if case == "declined" else ["aero.test"],
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    from test_native_protocol import Peer

    monkeypatch.setenv("SSL_CERT_FILE", str(authority_path))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path / "no-extra-roots"))
    peer = Peer(initialize=False, mode="native-session")
    try:
        port = server.socket.getsockname()[1]
        peer.send(
            {"id": 1, "operation": "navigate", "url": f"https://127.0.0.1:{port}"}
        )
        page = peer.receive()
        assert page["success"], page
        if case in {"hostname", "untrusted"}:
            signing_key = (
                rsa.generate_private_key(public_exponent=65537, key_size=2048)
                if case == "untrusted"
                else key
            )
            changed = leaf(
                "127.0.0.2" if case == "hostname" else "127.0.0.1",
                signing_key,
                "changed.pem",
            )
            tls.load_cert_chain(changed, key_path)
        expression = """(()=>{
            globalThis.outcome=null;globalThis.socketOpened=false;
            const socket=new WebSocket(URL,['aero.test']);
            socket.binaryType='arraybuffer';
            socket.onopen=()=>{globalThis.socketOpened=true;socket.send(new Uint8Array([0,128,255]));};
            socket.onmessage=e=>{globalThis.outcome={protocol:socket.protocol,bytes:Array.from(new Uint8Array(e.data))};socket.close();};
            socket.onclose=()=>{if(!globalThis.outcome)globalThis.outcome='closed';};
            return true;
        })()""".replace("URL", json.dumps(f"wss://127.0.0.1:{port}/echo"))
        peer.send({"id": 2, "operation": "evaluate", "expression": expression})
        assert peer.receive()["success"]
        deadline = time.monotonic() + 8
        serial = 3
        while time.monotonic() < deadline:
            peer.send(
                {
                    "id": serial,
                    "operation": "evaluate",
                    "expression": "globalThis.outcome",
                }
            )
            result = peer.receive()
            assert result["success"], result
            if result["value"] is not None:
                break
            serial += 1
            time.sleep(0.02)
        if case == "trusted":
            assert result["value"] == {"protocol": "aero.test", "bytes": [0, 128, 255]}
            assert received == ["aero.test"]
        else:
            assert result["value"] == "closed"
            assert received == ([None] if case == "declined" else [])
            peer.send(
                {
                    "id": serial + 1,
                    "operation": "evaluate",
                    "expression": "globalThis.socketOpened",
                }
            )
            assert peer.receive()["value"] is False
    finally:
        peer.close()
        server.shutdown()
        thread.join(timeout=2)
