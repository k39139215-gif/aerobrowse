"""MCP stdio tools with explicit owned browser sessions and safe errors."""

import asyncio
import ipaddress
import os
from contextlib import asynccontextmanager
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastmcp import Context, FastMCP
from pydantic import Field

from aerobrowse.errors import AeroError
from aerobrowse.http_auth import (
    MAX_TOKEN_BYTES,
    MIN_TOKEN_BYTES,
    TOKEN_ENV,
    EnvironmentBearerTokenVerifier,
)
from aerobrowse.runtime import ResourceLimits
from aerobrowse.sessions import SessionManager


def _operator_networks() -> tuple[str, ...]:
    raw = os.environ.get("AEROBROWSE_ALLOW_NETWORKS", "")
    if not raw:
        return ()
    try:
        values = raw.split(",")
        if len(values) > 16 or len(raw) > 1024:
            raise ValueError("too many development networks")
        return tuple(str(ipaddress.ip_network(value, strict=True)) for value in values)
    except ValueError as exc:
        raise AeroError(
            "INVALID_RUNTIME_CONFIG", "Invalid operator network allowlist"
        ) from exc


sessions = SessionManager(
    resource_limits=ResourceLimits.from_environment(),
    allow_networks=_operator_networks(),
)


@asynccontextmanager
async def lifespan(server: FastMCP):
    async def sweep():
        while True:
            await asyncio.sleep(10)
            await sessions.expire()

    task = asyncio.create_task(sweep())
    try:
        yield {}
    finally:
        task.cancel()
        # Collect only the explicitly cancelled child; cancellation of this parent propagates.
        await asyncio.gather(task, return_exceptions=True)
        await sessions.close_all()


mcp = FastMCP(
    "AeroBrowse",
    mask_error_details=True,
    strict_input_validation=True,
    lifespan=lifespan,
    auth=EnvironmentBearerTokenVerifier(),
)
SessionID = Annotated[str, Field(min_length=32, max_length=128)]
ActionID = Annotated[str, Field(pattern=r"^[0-9a-f]{32}:[1-9][0-9]{0,5}$")]
Generation = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
TabID = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


@mcp.tool()
async def browser_navigate(
    url: Annotated[str, Field(min_length=1, max_length=8192)],
    ctx: Context,
    force_js: bool = False,
    session_id: SessionID | None = None,
    compact: bool = False,
) -> dict[str, Any]:
    """Navigate; omit session_id to create an owned session, then reuse the returned ID."""
    try:
        sid = session_id or await sessions.create(ctx.session_id)
        return await sessions.call(
            ctx.session_id,
            sid,
            "navigate",
            url,
            force_fidelity=force_js,
            compact=compact,
        )
    except AeroError as exc:
        return exc.result()


@mcp.tool()
async def browser_snapshot(
    session_id: SessionID, ctx: Context, compact: bool = False
) -> dict[str, Any]:
    """Return the active page and fresh live action generation."""
    return await sessions.call(ctx.session_id, session_id, "snapshot", compact=compact)


@mcp.tool()
async def browser_pdf(
    session_id: SessionID, ctx: Context, landscape: bool = False
) -> dict[str, Any]:
    """Export the current page as a base64 PDF with application/pdf MIME type."""
    return await sessions.call(ctx.session_id, session_id, "pdf", landscape=landscape)


@mcp.tool()
async def browser_evaluate(
    session_id: SessionID,
    expression: Annotated[str, Field(min_length=1, max_length=65536)],
    ctx: Context,
    timeout_ms: Annotated[int, Field(ge=1, le=5000)] = 1000,
) -> dict[str, Any]:
    """Evaluate a synchronous JavaScript expression returning bounded JSON. Refresh action IDs afterwards."""
    return await sessions.call(
        ctx.session_id,
        session_id,
        "evaluate",
        expression=expression,
        timeout_ms=timeout_ms,
    )


@mcp.tool()
async def browser_storage(
    session_id: SessionID,
    ctx: Context,
    area: str = "local",
    action: str = "get",
    key: Annotated[str, Field(max_length=65536)] | None = None,
    value: Annotated[str, Field(max_length=65536)] | None = None,
) -> dict[str, Any]:
    """Get, set, remove or clear current-origin local/session storage in the owned session."""
    return await sessions.call(
        ctx.session_id,
        session_id,
        "storage",
        area=area,
        action=action,
        key=key,
        value=value,
    )


@mcp.tool()
async def browser_cookies(
    session_id: SessionID,
    ctx: Context,
    action: str = "get",
    name: Annotated[str, Field(max_length=4096)] | None = None,
    value: Annotated[str, Field(max_length=4096)] | None = None,
) -> dict[str, Any]:
    """Get, set or clear cookies applicable to the current URL in the owned browser context."""
    return await sessions.call(
        ctx.session_id, session_id, "cookies", action=action, name=name, value=value
    )


@mcp.tool()
async def browser_click(
    session_id: SessionID, action_id: ActionID, generation: Generation, ctx: Context
) -> dict[str, Any]:
    """Click a live action from the specified snapshot generation."""
    return await sessions.call(
        ctx.session_id, session_id, "click", action_id, generation=generation
    )


@mcp.tool()
async def browser_fill(
    session_id: SessionID,
    action_id: ActionID,
    generation: Generation,
    value: Annotated[str, Field(max_length=65536)],
    ctx: Context,
) -> dict[str, Any]:
    """Fill a live field. Values are not echoed or logged."""
    return await sessions.call(
        ctx.session_id, session_id, "fill", action_id, value, generation=generation
    )


@mcp.tool()
async def browser_select(
    session_id: SessionID,
    action_id: ActionID,
    generation: Generation,
    value: Annotated[str, Field(max_length=8192)],
    ctx: Context,
) -> dict[str, Any]:
    """Select an option by value on a live select control."""
    return await sessions.call(
        ctx.session_id, session_id, "select", action_id, value, generation=generation
    )


@mcp.tool()
async def browser_check(
    session_id: SessionID,
    action_id: ActionID,
    generation: Generation,
    checked: bool,
    ctx: Context,
) -> dict[str, Any]:
    """Check or uncheck a live checkbox."""
    return await sessions.call(
        ctx.session_id, session_id, "perform", "check", action_id, checked, generation
    )


@mcp.tool()
async def browser_press(
    session_id: SessionID,
    action_id: ActionID,
    generation: Generation,
    key: Annotated[str, Field(max_length=64)],
    ctx: Context,
) -> dict[str, Any]:
    """Send a keyboard key to a live element."""
    return await sessions.call(
        ctx.session_id, session_id, "perform", "press", action_id, key, generation
    )


@mcp.tool()
async def browser_scroll(
    session_id: SessionID,
    ctx: Context,
    x: Annotated[int, Field(ge=-10000, le=10000)] = 0,
    y: Annotated[int, Field(ge=-10000, le=10000)] = 600,
) -> dict[str, Any]:
    """Scroll the active live page by bounded pixels."""
    return await sessions.call(ctx.session_id, session_id, "scroll", x, y)


@mcp.tool()
async def browser_wait(
    session_id: SessionID,
    ctx: Context,
    action_id: ActionID | None = None,
    generation: Generation | None = None,
    timeout_ms: Annotated[int, Field(ge=1, le=30000)] = 5000,
    name: Annotated[str, Field(min_length=1, max_length=512)] | None = None,
    role: Annotated[str, Field(max_length=32)] | None = None,
) -> dict[str, Any]:
    """Validate an ID, or wait for an enabled control by exact accessible name/role.

    Discovery returns fresh action IDs without executing them. Never remaps old IDs.
    """
    return await sessions.call(
        ctx.session_id,
        session_id,
        "wait",
        action_id,
        generation,
        timeout_ms,
        name=name,
        role=role,
    )


@mcp.tool()
async def browser_screenshot(session_id: SessionID, ctx: Context) -> dict[str, Any]:
    """Return bounded base64 PNG; screenshots can contain sensitive page content."""
    return await sessions.call(ctx.session_id, session_id, "screenshot")


@mcp.tool()
async def browser_tabs(session_id: SessionID, ctx: Context) -> dict[str, Any]:
    """List opaque context-owned tab IDs; page-created popups remain denied."""
    return await sessions.call(ctx.session_id, session_id, "tabs")


@mcp.tool()
async def browser_new_tab(
    session_id: SessionID,
    url: Annotated[str, Field(min_length=1, max_length=8192)],
    ctx: Context,
) -> dict[str, Any]:
    """Open and activate a validated URL, up to eight tabs per owned session."""
    return await sessions.call(ctx.session_id, session_id, "new_tab", url)


@mcp.tool()
async def browser_switch_tab(
    session_id: SessionID, tab_id: TabID, ctx: Context
) -> dict[str, Any]:
    """Activate an owned tab and return a fresh action generation."""
    return await sessions.call(ctx.session_id, session_id, "switch_tab", tab_id)


@mcp.tool()
async def browser_close_tab(
    session_id: SessionID, tab_id: TabID, ctx: Context
) -> dict[str, Any]:
    """Close an owned tab and return the remaining active page, if any."""
    return await sessions.call(ctx.session_id, session_id, "close_tab", tab_id)


@mcp.tool()
async def browser_back(session_id: SessionID, ctx: Context) -> dict[str, Any]:
    """Navigate backward in the active Chromium tab's validated history."""
    return await sessions.call(ctx.session_id, session_id, "back")


@mcp.tool()
async def browser_forward(session_id: SessionID, ctx: Context) -> dict[str, Any]:
    """Navigate forward in the active Chromium tab's validated history."""
    return await sessions.call(ctx.session_id, session_id, "forward")


@mcp.tool()
async def browser_reload(session_id: SessionID, ctx: Context) -> dict[str, Any]:
    """Reload the active tab and return fresh generation-scoped actions."""
    return await sessions.call(ctx.session_id, session_id, "reload")


@mcp.tool()
async def browser_find_text(
    session_id: SessionID,
    query: Annotated[str, Field(min_length=1, max_length=512)],
    ctx: Context,
    case_sensitive: bool = False,
    max_results: Annotated[int, Field(ge=1, le=20)] = 5,
) -> dict[str, Any]:
    """Find bounded text matches in the current snapshot without changing page state."""
    result = await sessions.call(ctx.session_id, session_id, "snapshot")
    if not result.get("success"):
        return result
    markdown = result.get("markdown")
    if not isinstance(markdown, str):
        return {
            "success": False,
            "session_id": session_id,
            "error": {
                "code": "SNAPSHOT_CONTENT_UNAVAILABLE",
                "message": "The active page has no searchable text snapshot",
            },
        }
    original_offsets: list[int] = []
    if case_sensitive:
        haystack, needle = markdown, query
    else:
        folded: list[str] = []
        for original_index, character in enumerate(markdown):
            value = character.casefold()
            folded.append(value)
            original_offsets.extend([original_index] * len(value))
        haystack, needle = "".join(folded), query.casefold()
    matches: list[dict[str, Any]] = []
    offset = 0
    truncated = False
    while True:
        index = haystack.find(needle, offset)
        if index < 0:
            break
        end_index = index + len(needle)
        if not case_sensitive:
            starts_character = (
                index == 0 or original_offsets[index] != original_offsets[index - 1]
            )
            ends_character = (
                end_index == len(haystack)
                or original_offsets[end_index - 1] != original_offsets[end_index]
            )
            if not starts_character or not ends_character:
                # A match must cover complete original characters. Casefold can expand
                # one character (for example ß -> ss), so a partial match is spurious.
                offset = index + 1
                continue
        if len(matches) == max_results:
            truncated = True
            break
        original_start = original_offsets[index] if not case_sensitive else index
        original_end = (
            original_offsets[end_index - 1] + 1 if not case_sensitive else end_index
        )
        matches.append(
            {
                "position": original_start,
                "snippet": markdown[
                    max(0, original_start - 80) : min(len(markdown), original_end + 80)
                ],
            }
        )
        offset = end_index
    return {
        "success": True,
        "session_id": session_id,
        "query": query,
        "case_sensitive": case_sensitive,
        "matches": matches,
        "truncated": truncated,
    }


@mcp.tool()
async def browser_capabilities() -> dict[str, Any]:
    """Discover supported operations, bounds and recovery instructions before browsing."""
    from aerobrowse.engine import AeroBrowser

    # No engine creation is needed for this static capability contract.
    return AeroBrowser.capabilities()


@mcp.tool()
async def browser_close(session_id: SessionID, ctx: Context) -> dict[str, Any]:
    """Close only this client's specified session."""
    return await sessions.close(ctx.session_id, session_id)


async def _run_bounded_stdio() -> None:
    from fastmcp.server.context import reset_transport, set_transport
    from mcp.server.lowlevel import NotificationOptions

    from aerobrowse.mcp_transport import bounded_stdio_server

    token = set_transport("stdio")
    try:
        async with (
            mcp._lifespan_manager(),
            bounded_stdio_server() as (read_stream, write_stream),
        ):
            await mcp._mcp_server.run(
                read_stream,
                write_stream,
                mcp._mcp_server.create_initialization_options(
                    notification_options=NotificationOptions(tools_changed=True)
                ),
            )
    finally:
        reset_transport(token)


def _is_loopback_bind(host: str) -> bool:
    value = host.strip().strip("[]").lower()
    if value == "localhost":
        return True
    try:
        return ipaddress.ip_address(value).is_loopback
    except ValueError:
        return False


def _http_allowlists() -> tuple[list[str] | None, list[str] | None]:
    raw_hosts = os.environ.get("AEROBROWSE_MCP_ALLOWED_HOSTS", "")
    hosts: list[str] = []
    if raw_hosts:
        if len(raw_hosts) > 2048:
            raise AeroError(
                "INVALID_RUNTIME_CONFIG", "Invalid allowed-host configuration"
            )
        for item in raw_hosts.split(","):
            value = item.strip()
            parsed = urlsplit("//" + value)
            try:
                valid_port = parsed.port is None or 1 <= parsed.port <= 65535
            except ValueError:
                valid_port = False
            if (
                not value
                or any(char.isspace() for char in value)
                or any(char in value for char in "/?#@*")
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or parsed.path
                or parsed.query
                or parsed.fragment
                or not valid_port
            ):
                raise AeroError(
                    "INVALID_RUNTIME_CONFIG", "Invalid allowed-host configuration"
                )
            hosts.append(value)
        if len(hosts) > 32 or len(set(hosts)) != len(hosts):
            raise AeroError(
                    "INVALID_RUNTIME_CONFIG", "Invalid allowed-host configuration"
                )

    raw_origins = os.environ.get("AEROBROWSE_MCP_ALLOWED_ORIGINS", "")
    origins: list[str] = []
    if raw_origins:
        if len(raw_origins) > 4096:
            raise AeroError(
                "INVALID_RUNTIME_CONFIG", "Invalid allowed-origin configuration"
            )
        for item in raw_origins.split(","):
            value = item.strip()
            parsed = urlsplit(value)
            try:
                valid_port = parsed.port is None or 1 <= parsed.port <= 65535
            except ValueError:
                valid_port = False
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or not parsed.netloc
                or parsed.username is not None
                or parsed.password is not None
                or parsed.path
                or parsed.query
                or parsed.fragment
                or not valid_port
                or any(char.isspace() for char in value)
                or "*" in value
            ):
                raise AeroError(
                    "INVALID_RUNTIME_CONFIG", "Invalid allowed-origin configuration"
                )
            origins.append(value)
        if len(origins) > 32 or len(set(origins)) != len(origins):
            raise AeroError(
                    "INVALID_RUNTIME_CONFIG", "Invalid allowed-origin configuration"
                )

    return hosts or None, origins or None


def run_mcp(
    transport: str = "stdio",
    host: str = "127.0.0.1",
    port: int = 8000,
) -> None:
    if transport == "stdio":
        asyncio.run(_run_bounded_stdio())
        return
    if transport != "http":
        raise AeroError("INVALID_ARGUMENT", "MCP transport must be stdio or http")
    if not 1 <= port <= 65535:
        raise AeroError("INVALID_ARGUMENT", "MCP HTTP port must be between 1 and 65535")

    token = os.environ.get(TOKEN_ENV, "")
    if (
        not token.isascii()
        or not MIN_TOKEN_BYTES <= len(token.encode("ascii")) <= MAX_TOKEN_BYTES
    ):
        raise AeroError(
            "INVALID_RUNTIME_CONFIG",
            "HTTP MCP requires an AEROBROWSE_MCP_TOKEN bearer token of at least 32 ASCII bytes",
        )

    allowed_hosts, allowed_origins = _http_allowlists()
    if not _is_loopback_bind(host) and not allowed_hosts:
        raise AeroError(
            "INVALID_RUNTIME_CONFIG",
            "A non-loopback HTTP MCP bind requires AEROBROWSE_MCP_ALLOWED_HOSTS (an exact allowed-host list)",
        )

    # HTTP mode is always authenticated and uses FastMCP's strict Host/Origin
    # guard. Remote deployments must terminate TLS at a trusted reverse proxy.
    mcp.run(
        transport="http",
        host=host,
        port=port,
        host_origin_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )


if __name__ == "__main__":
    run_mcp()
