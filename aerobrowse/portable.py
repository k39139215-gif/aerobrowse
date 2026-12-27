"""Bounded portable data; no host paths or browser profile mounting."""

import base64
import binascii
import json
import re
from importlib.resources import files
from typing import Any

from aerobrowse.errors import AeroError

LIMIT = 2 * 1024 * 1024
RUNTIME = (
    files("aerobrowse").joinpath("portable_runtime.js").read_text(encoding="utf-8")
)


def upload_value(name: str, data: str, mime_type: str) -> dict[str, Any]:
    if (
        not isinstance(name, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ -]{0,127}", name)
        or not isinstance(mime_type, str)
        or not re.fullmatch(r"[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+", mime_type)
        or not isinstance(data, str)
    ):
        raise AeroError("INVALID_ARGUMENT", "Invalid inline file metadata")
    if len(data) > 4 * ((LIMIT + 2) // 3):
        raise AeroError("REQUEST_TOO_LARGE", "Inline file exceeds 2 MiB")
    try:
        raw = base64.b64decode(data, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise AeroError("INVALID_ARGUMENT", "File data must be base64") from exc
    if len(raw) > LIMIT:
        raise AeroError("REQUEST_TOO_LARGE", "Inline file exceeds 2 MiB")
    return {"name": name, "data": data, "mime_type": mime_type}


def state_cookies(state: Any) -> list[dict[str, Any]]:
    if not isinstance(state, dict):
        raise AeroError("INVALID_ARGUMENT", "State must be an object")
    if (
        len(json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode())
        > LIMIT
    ):
        raise AeroError("REQUEST_TOO_LARGE", "State exceeds 2 MiB")
    cookies = state.get("cookies")
    if not isinstance(cookies, list) or len(cookies) > 100:
        raise AeroError("INVALID_ARGUMENT", "State requires at most 100 cookies")
    for cookie in cookies:
        if (
            not isinstance(cookie, dict)
            or set(cookie)
            != {"name", "value", "path", "secure", "httpOnly", "sameSite"}
            or not isinstance(cookie["name"], str)
            or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", cookie["name"])
            or not isinstance(cookie["value"], str)
            or any(ord(c) < 33 or ord(c) > 126 or c in ';,"\\' for c in cookie["value"])
            or not isinstance(cookie["path"], str)
            or not cookie["path"].startswith("/")
            or any(ord(c) < 32 or ord(c) == 127 for c in cookie["path"])
            or type(cookie["secure"]) is not bool
            or type(cookie["httpOnly"]) is not bool
            or not isinstance(cookie["sameSite"], str)
            or cookie["sameSite"] not in {"Strict", "Lax", "None"}
        ):
            raise AeroError("INVALID_ARGUMENT", "Invalid portable cookie")
    return cookies
