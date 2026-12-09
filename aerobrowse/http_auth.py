"""Environment-backed bearer authentication for remote AeroBrowse MCP."""

from __future__ import annotations

import hashlib
import hmac
import os

from fastmcp.server.auth import AccessToken, AuthProvider

TOKEN_ENV = "AEROBROWSE_MCP_TOKEN"
MIN_TOKEN_BYTES = 32
MAX_TOKEN_BYTES = 512


class EnvironmentBearerTokenVerifier(AuthProvider):
    """Verify one operator-managed bearer token without storing it in source.

    The configured secret is read for each request so operators can rotate it
    by restarting or updating the process environment. Only its SHA-256 digest
    is compared; raw credentials are never logged or placed in claims.
    """

    def __init__(self) -> None:
        super().__init__()

    async def verify_token(self, token: str) -> AccessToken | None:
        configured = os.environ.get(TOKEN_ENV, "")
        if not configured or not token:
            return None
        if not configured.isascii() or not token.isascii():
            return None
        configured_bytes = configured.encode("ascii")
        token_bytes = token.encode("ascii")
        if not MIN_TOKEN_BYTES <= len(configured_bytes) <= MAX_TOKEN_BYTES:
            return None
        if not 1 <= len(token_bytes) <= MAX_TOKEN_BYTES:
            return None

        expected = hashlib.sha256(configured_bytes).digest()
        supplied = hashlib.sha256(token_bytes).digest()
        if not hmac.compare_digest(expected, supplied):
            return None

        return AccessToken(
            token=token,
            client_id="aerobrowse-operator",
            scopes=["browser:control"],
            expires_at=None,
            claims={"sub": "aerobrowse-operator"},
        )
