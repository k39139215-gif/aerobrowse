import pytest

from aerobrowse.errors import AeroError
from aerobrowse.http_auth import TOKEN_ENV, EnvironmentBearerTokenVerifier


@pytest.mark.asyncio
async def test_environment_bearer_token_is_verified_without_exposing_secret(
    monkeypatch,
):
    secret = "a" * 48
    monkeypatch.setenv(TOKEN_ENV, secret)
    verifier = EnvironmentBearerTokenVerifier()

    accepted = await verifier.verify_token(secret)
    assert accepted is not None
    assert accepted.client_id == "aerobrowse-operator"
    assert accepted.scopes == ["browser:control"]
    assert secret not in str(accepted.claims)

    assert await verifier.verify_token("b" * 48) is None


@pytest.mark.asyncio
async def test_missing_short_or_oversized_token_is_rejected(monkeypatch):
    verifier = EnvironmentBearerTokenVerifier()
    monkeypatch.delenv(TOKEN_ENV, raising=False)
    assert await verifier.verify_token("a" * 48) is None

    monkeypatch.setenv(TOKEN_ENV, "short")
    assert await verifier.verify_token("short") is None

    monkeypatch.setenv(TOKEN_ENV, "a" * 513)
    assert await verifier.verify_token("a" * 513) is None


@pytest.mark.asyncio
async def test_non_ascii_bearer_token_is_rejected(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV, "a" * 48)
    verifier = EnvironmentBearerTokenVerifier()
    assert await verifier.verify_token("é" * 48) is None


def test_http_transport_requires_long_bearer_token(monkeypatch):
    from aerobrowse import mcp_server

    monkeypatch.delenv(TOKEN_ENV, raising=False)
    with pytest.raises(AeroError, match="bearer token"):
        mcp_server.run_mcp(transport="http", host="127.0.0.1", port=8000)


def test_remote_http_transport_requires_explicit_host_allowlist(monkeypatch):
    from aerobrowse import mcp_server

    monkeypatch.setenv(TOKEN_ENV, "a" * 48)
    monkeypatch.delenv("AEROBROWSE_MCP_ALLOWED_HOSTS", raising=False)
    with pytest.raises(AeroError, match="ALLOWED_HOSTS"):
        mcp_server.run_mcp(transport="http", host="0.0.0.0", port=8000)


def test_http_transport_uses_auth_and_strict_host_origin_guard(monkeypatch):
    from aerobrowse import mcp_server

    captured = {}
    monkeypatch.setenv(TOKEN_ENV, "a" * 48)
    monkeypatch.setenv("AEROBROWSE_MCP_ALLOWED_HOSTS", "mcp.example.com")
    monkeypatch.setenv("AEROBROWSE_MCP_ALLOWED_ORIGINS", "https://agent.example.com")

    def fake_run(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(mcp_server.mcp, "run", fake_run)
    mcp_server.run_mcp(transport="http", host="0.0.0.0", port=8123)

    assert captured["transport"] == "http"
    assert captured["host"] == "0.0.0.0"
    assert captured["port"] == 8123
    assert captured["host_origin_protection"] is True
    assert captured["allowed_hosts"] == ["mcp.example.com"]
    assert captured["allowed_origins"] == ["https://agent.example.com"]


def test_http_transport_rejects_wildcard_host_allowlist(monkeypatch):
    from aerobrowse import mcp_server

    monkeypatch.setenv(TOKEN_ENV, "a" * 48)
    monkeypatch.setenv("AEROBROWSE_MCP_ALLOWED_HOSTS", "*")
    with pytest.raises(AeroError, match="allowed-host"):
        mcp_server.run_mcp(transport="http", host="0.0.0.0", port=8000)
