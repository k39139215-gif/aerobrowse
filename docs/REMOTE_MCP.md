# Remote MCP over Streamable HTTP

AeroBrowse keeps bounded stdio as the default for local desktop clients. It also
supports authenticated Streamable HTTP for clients that need a network endpoint.

## Start a local endpoint

Generate a random bearer token with at least 32 ASCII bytes:

```sh
export AEROBROWSE_MCP_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
aero mcp --transport http --host 127.0.0.1 --port 8000
```

The endpoint is `http://127.0.0.1:8000/mcp/`. Configure the MCP client to use
that URL and send `Authorization: Bearer <token>`. Do not put the token in
source control, command-line arguments, browser URLs, or logs.

## Remote deployment

Bind only on a private interface and terminate TLS at a trusted reverse proxy.
The server refuses a non-loopback bind unless an explicit host allowlist is
configured:

```sh
export AEROBROWSE_MCP_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export AEROBROWSE_MCP_ALLOWED_HOSTS="mcp.example.com"
export AEROBROWSE_MCP_ALLOWED_ORIGINS="https://agent.example.com"
aero mcp --transport http --host 0.0.0.0 --port 8000
```

`AEROBROWSE_MCP_ALLOWED_HOSTS` is a comma-separated exact host list; wildcard
entries are rejected. `AEROBROWSE_MCP_ALLOWED_ORIGINS` is an optional
comma-separated list of exact HTTP(S) origins for browser-based MCP clients.
FastMCP's strict Host/Origin guard is enabled for every HTTP deployment.

Place a reverse proxy in front of the service for HTTPS, request-size limits,
connection limits and network access policy. Do not expose the plain HTTP
listener directly to the public internet. Keep the upstream bound to a private
interface or protected container network.

## Security and ownership boundaries

- HTTP transport always requires `AEROBROWSE_MCP_TOKEN`; a missing, non-ASCII,
  shorter-than-32-byte or oversized token prevents startup.
- The verifier stores only a SHA-256 digest for comparison and uses a
  constant-time digest comparison. The raw token is never logged or returned.
- One configured token represents one operator identity. This is a shared
  operator credential, **not** per-user identity, OAuth, tenant-level
  authorization or a multi-tenant hosting system.
- MCP transport sessions remain distinct, and AeroBrowse's session manager
  continues to bind browser session IDs to the authenticated MCP transport
  session. Possession of a browser session ID alone does not transfer ownership.
- Browser egress restrictions, Linux namespace isolation, cgroup quotas,
  bounded queues and worker supervision remain in force. HTTP transport does
  not enable WebSockets, service workers, file transfer or page Authorization
  forwarding.
- Rotate the token by changing the process environment and restarting the
  service. Use a secret manager in deployed environments.

The local stdio transport remains unchanged and does not require this token.
