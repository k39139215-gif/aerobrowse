"""Malformed real stdio requests get fixed envelopes and preserve framing."""

import json

import pytest


@pytest.mark.parametrize(
    "payload,code",
    [
        (b"{", -32700),
        (b"\xff", -32700),
        (b"[]", -32600),
        (b'{"secret":"DO_NOT_ECHO","secret":1}', -32600),
        (b'{"a":' + b"[" * 40 + b"0" + b"]" * 40 + b"}", -32600),
        (b'{"jsonrpc":"2.0","id":true,"method":"ping"}', -32600),
        (b'{"jsonrpc":"2.0","id":4,"method":[]}', -32600),
        (
            b'{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":42}}',
            -32602,
        ),
        (json.dumps({"a": list(range(2049))}).encode(), -32600),
    ],
    ids=[
        "truncated-json",
        "invalid-utf8",
        "batch",
        "duplicate-key",
        "nested",
        "bool-id",
        "wrong-method-type",
        "wrong-params-type",
        "large-array",
    ],
)
def test_malformed_frame_has_safe_envelope_then_ping_recovers(peer, payload, code):
    peer.initialize()
    peer.raw(payload + b"\n")
    response = peer.receive()
    assert response["jsonrpc"] == "2.0"
    assert response["error"]["code"] == code
    assert set(response["error"]) == {"code", "message"}
    assert "DO_NOT_ECHO" not in json.dumps(response)
    peer.send({"jsonrpc": "2.0", "id": 777, "method": "ping"})
    assert peer.receive() == {"jsonrpc": "2.0", "id": 777, "result": {}}
    assert peer.process.poll() is None


def test_eof_inside_frame_returns_safe_error_and_clean_exit(peer):
    peer.initialize()
    peer.raw(b'{"secret":"DO_NOT_ECHO')
    peer.process.stdin.close()
    assert peer.receive() == {
        "jsonrpc": "2.0",
        "id": None,
        "error": {"code": -32700, "message": "Incomplete MCP frame"},
    }
    assert peer.process.wait(timeout=10) == 0
