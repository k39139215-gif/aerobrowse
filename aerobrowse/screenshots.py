"""Host-side output and bounded visual options. No browser imports."""

import os
from pathlib import Path
from urllib.parse import urlsplit

from aerobrowse.errors import AeroError

MAX_CONCURRENCY = 5
_RESOURCE_TYPES = frozenset({"media", "font", "image", "tracker"})
_TRACKER_HOSTS = (
    "google-analytics.com",
    "googletagmanager.com",
    "doubleclick.net",
    "googlesyndication.com",
)


def parse_resources(value: str) -> frozenset[str]:
    if isinstance(value, str) and len(value) <= 128:
        names = frozenset(part.strip().lower() for part in value.split(","))
        if names <= _RESOURCE_TYPES:
            return names
    raise AeroError(
        "INVALID_ARGUMENT",
        "Use a comma-separated list of media, font, image or tracker",
    )


class ResourceFilter:
    """One batch's explicit subresource exclusions and aggregate counts."""

    def __init__(self, value: str):
        self.selected = parse_resources(value)
        self.counts: dict[str, int] = {}

    def blocks(self, kind: str, url: str) -> bool:
        if kind == "document":
            return False
        if kind not in self.selected:
            if "tracker" not in self.selected:
                return False
            try:
                host = (urlsplit(url).hostname or "").rstrip(".")
            except ValueError:
                return False
            if not any(
                host == domain or host.endswith("." + domain)
                for domain in _TRACKER_HOSTS
            ):
                return False
            kind = "tracker"
        self.counts[kind] = self.counts.get(kind, 0) + 1
        return True


def validate_concurrency(concurrency: int) -> None:
    if type(concurrency) is not int or not 1 <= concurrency <= MAX_CONCURRENCY:
        raise AeroError(
            "INVALID_ARGUMENT",
            f"Concurrency must be an integer from 1 to {MAX_CONCURRENCY}",
        )


def validate_options(full_page: bool, viewport: tuple[int, int] | None) -> None:
    if not isinstance(full_page, bool):
        raise AeroError("INVALID_ARGUMENT", "full_page must be a boolean")
    if viewport is not None and (
        not isinstance(viewport, (tuple, list))
        or len(viewport) != 2
        or any(type(n) is not int or not 1 <= n <= 4096 for n in viewport)
    ):
        raise AeroError("INVALID_ARGUMENT", "Viewport dimensions must be 1 to 4096")


def output_path(path: str | Path) -> Path:
    if (
        not isinstance(path, (str, Path))
        or "\0" in str(path)
        or Path(path).suffix.lower() != ".png"
    ):
        raise AeroError("INVALID_ARGUMENT", "Screenshot output must be a .png path")
    return Path(path)


def save_png(path: Path, data: bytes) -> None:
    # The worker never sees the caller's filesystem path. Exclusive creation
    # rejects existing files, including symlinks, without a check/use race.
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AeroError("SCREENSHOT_FAILED", "Invalid PNG response")
    try:
        with open(
            path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)
        ) as stream:
            stream.write(data)
    except OSError:
        raise AeroError(
            "SCREENSHOT_WRITE_FAILED", "Cannot create screenshot output"
        ) from None
