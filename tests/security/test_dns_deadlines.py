"""Admission and DNS share a deadline, even when broker concurrency is higher."""

import socket
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from aerobrowse import security
from aerobrowse.errors import AeroError
from aerobrowse.security import NetworkPolicy


def test_eight_requests_queue_for_four_slow_resolvers(monkeypatch):
    gate = threading.Barrier(8)
    wave = threading.Barrier(4)
    entered = threading.Event()
    release = threading.Event()
    waiting = threading.Event()
    lock = threading.Lock()
    admissions = 0

    class Slots(threading.BoundedSemaphore):
        def acquire(self, *args, **kwargs):
            nonlocal admissions
            with lock:
                admissions += 1
                if admissions == 8:
                    waiting.set()
            return super().acquire(*args, **kwargs)

    def slow_dns(host, port, *_):
        wave.wait(6)
        entered.set()
        assert release.wait(6)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

    monkeypatch.setattr(security, "_dns_slots", Slots(4))
    monkeypatch.setattr(socket, "getaddrinfo", slow_dns)
    policy = NetworkPolicy(allow_networks=("127.0.0.1/32",))

    def lookup(index):
        gate.wait(6)
        try:
            return policy.validate(f"https://host{index}.example", timeout=8).addresses
        except AeroError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=8) as pool:
        jobs = [pool.submit(lookup, n) for n in range(8)]
        try:
            assert entered.wait(6) and waiting.wait(6)
        finally:
            release.set()
        assert Counter(job.result(8) for job in jobs) == {("127.0.0.1",): 8}


def test_lookup_only_gets_time_remaining_after_admission(monkeypatch):
    slots = Mock()
    workers = Mock()
    result = workers.submit.return_value
    result.result.side_effect = TimeoutError
    monkeypatch.setattr(security, "_dns_slots", slots)
    monkeypatch.setattr(security, "_resolver", lambda: workers)
    monkeypatch.setattr(
        security, "time", Mock(monotonic=Mock(side_effect=[10.0, 10.75]))
    )
    with pytest.raises(AeroError) as error:
        NetworkPolicy._resolve("host.example", 443, 1.0)
    assert error.value.code == "TIMEOUT"
    slots.acquire.assert_called_once_with(timeout=1.0)
    result.result.assert_called_once_with(timeout=0.25)
    slots.release.assert_not_called()
    result.add_done_callback.call_args.args[0](result)
    slots.release.assert_called_once()


def test_busy_and_failed_submission_do_not_expand_capacity(monkeypatch):
    slots = threading.BoundedSemaphore(1)
    slots.acquire()
    monkeypatch.setattr(security, "_dns_slots", slots)
    with pytest.raises(AeroError) as error:
        NetworkPolicy._resolve("host.example", 443, 0.01)
    assert error.value.code == "DNS_BUSY"
    slots.release()
    workers = Mock()
    workers.submit.side_effect = RuntimeError("shutting down")
    monkeypatch.setattr(security, "_resolver", lambda: workers)
    with pytest.raises(RuntimeError, match="shutting down"):
        NetworkPolicy._resolve("host.example", 443, 1.0)
    assert slots.acquire(blocking=False)
    assert not slots.acquire(blocking=False)
    slots.release()
