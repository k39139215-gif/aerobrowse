"""Owned WSS certificates and subprotocol negotiation through isolated Chromium."""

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
from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from aerobrowse.fidelity import FidelityEngine
from aerobrowse.security import NetworkPolicy


@pytest.mark.browser
@pytest.mark.parametrize(
    "case", ["trusted", "untrusted", "hostname", "declined", "multiple"]
)
def test_wss_certificate_and_subprotocol(case, tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Owned WSS fixture")])
    now = datetime.datetime.now(datetime.UTC)
    address = "127.0.0.2" if case == "hostname" else "127.0.0.1"
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address(address))]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    certificate_path = tmp_path / "certificate.pem"
    key_path = tmp_path / "key.pem"
    certificate_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_tls.load_cert_chain(certificate_path, key_path)
    handshakes = []

    def process_request(connection, request):
        if request.headers.get("Upgrade", "").lower() != "websocket":
            return connection.respond(200, "<h1>Owned TLS socket</h1>")

    def echo(connection):
        handshakes.append(connection.subprotocol)
        try:
            for value in connection:
                connection.send(value)
        except ConnectionClosed:
            pass

    selected = None if case == "declined" else ["aero.test"]
    server = serve(
        echo,
        "127.0.0.1",
        0,
        ssl=server_tls,
        process_request=process_request,
        subprotocols=selected,
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    engine = FidelityEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    try:
        context = ssl.create_default_context(cafile=str(certificate_path))
        # Load the owned mismatched fixture page before testing strict socket hostname checks.
        if case == "hostname":
            context.check_hostname = False
        engine.transport._tls_context = context
        port = server.socket.getsockname()[1]
        origin = f"https://127.0.0.1:{port}"
        assert engine.navigate(origin)["success"]
        context.check_hostname = True
        if case == "untrusted":
            engine.transport._tls_context = ssl.create_default_context()
        protocols = ["aero.test", "other"] if case == "multiple" else ["aero.test"]
        expression = """(()=>{
            globalThis.outcome=null;globalThis.opened=false;
            const socket=new WebSocket(URL,PROTOCOLS);
            socket.binaryType='arraybuffer';
            socket.onopen=()=>{globalThis.opened=true;socket.send(new Uint8Array([0,128,255]));};
            socket.onmessage=e=>{globalThis.outcome={protocol:socket.protocol,bytes:Array.from(new Uint8Array(e.data))};socket.close();};
            socket.onclose=()=>{if(!globalThis.outcome)globalThis.outcome='closed';};
            return true;
        })()""".replace("URL", json.dumps(f"wss://127.0.0.1:{port}/echo")).replace(
            "PROTOCOLS", json.dumps(protocols)
        )
        assert engine.evaluate(expression)["success"]
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            result = engine.evaluate("globalThis.outcome")["value"]
            if result is not None:
                break
            time.sleep(0.02)
        if case == "trusted":
            assert result == {"protocol": "aero.test", "bytes": [0, 128, 255]}
            assert handshakes == ["aero.test"]
        else:
            assert result == "closed"
            assert engine.evaluate("globalThis.opened")["value"] is False
            assert handshakes == ([None] if case == "declined" else [])
    finally:
        engine.close()
        server.shutdown()
        thread.join(timeout=2)
