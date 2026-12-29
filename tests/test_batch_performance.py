"""Screenshot quota scope, optional system font cache and validated DNS reuse."""

import socket
import sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from aerobrowse import AeroBrowser
from aerobrowse.errors import AeroError
from aerobrowse.isolation import IsolatedLauncher
from aerobrowse.runtime import ResourceLimits
from aerobrowse.security import Destination, SafeTransport


def test_cpu_override_is_batch_only_and_preserves_operator_limits(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("AEROBROWSE_SESSION_TASKS", "173")
    expected = ResourceLimits.from_environment()
    assert expected.cpu_percent == 100
    seen = []

    def intercept(browser, operation, *args, **kwargs):
        seen.append(browser._pool.limits)
        raise AeroError("TEST_STOP", "captured limits")

    with (
        patch.object(AeroBrowser, "_call", intercept),
        pytest.raises(AeroError, match="captured limits"),
    ):
        AeroBrowser.screenshot_batch(["https://example.org/"], tmp_path, concurrency=5)
    assert seen == [replace(expected, cpu_percent=200)]
    assert seen[0].global_cpu_percent == 200
    with AeroBrowser(default_mode="fidelity") as regular:
        assert regular._pool.limits == expected


@pytest.mark.parametrize("present", [True, False])
def test_system_font_cache_mount_is_optional_and_read_only(
    tmp_path, monkeypatch, present
):
    cache = "/var/cache/fontconfig"
    browser = tmp_path / "chromium"
    browser.touch()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr("aerobrowse.isolation.shutil.which", lambda _: "/usr/bin/bwrap")
    exists = Path.exists
    monkeypatch.setattr(
        Path, "exists", lambda p: present if p.as_posix() == cache else exists(p)
    )
    command = IsolatedLauncher.command(str(browser))
    assert command.count(cache) == (2 if present else 0)
    if present:
        i = command.index(cache)
        assert command[i - 1 : i + 2] == ["--ro-bind", cache, cache]
    assert "/var/cache" not in command and "--unshare-net" in command


def test_pool_matches_only_same_origin_and_same_pins_in_any_order():
    transport = SafeTransport(keep_alive=True)
    target = Destination(
        "https://example.org/",
        "example.org",
        443,
        "https",
        ("93.184.216.35", "93.184.216.34"),
    )
    reverse = replace(target, addresses=target.addresses[::-1])
    client, peer = socket.socketpair()
    try:
        first = transport._connection(target, 1)
        assert first.target.addresses == target.addresses
        first.sock = client
        transport._release_connection(target, first)
        for other in (
            replace(target, host="other.example"),
            replace(target, port=8443),
            replace(target, scheme="http"),
            replace(target, addresses=target.addresses[:1]),
            replace(target, addresses=("93.184.216.34", "93.184.216.36")),
        ):
            fresh = transport._connection(other, 1)
            assert fresh is not first
            fresh.close()
        reused = transport._connection(reverse, 2)
        assert reused is first
        assert reused.sock.gettimeout() == 2
        transport._release_connection(reverse, reused)
        assert transport._connection(target, 1) is first
        first.close()
    finally:
        transport.close()
        client.close()
        peer.close()
