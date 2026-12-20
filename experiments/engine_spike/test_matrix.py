import sys

from experiments.engine_spike.matrix import ROOT, worker_command


def test_worker_command_reuses_an_existing_portable_cgroup(monkeypatch):
    monkeypatch.setenv("AEROBROWSE_CGROUP_ROOT", "/sys/fs/cgroup/owned")

    command = worker_command({"id": "react"}, "http://127.0.0.1:1234")

    assert command == [
        sys.executable,
        "-m",
        "experiments.engine_spike.matrix",
        "child",
        '{"id": "react"}',
        "http://127.0.0.1:1234",
    ]


def test_worker_command_keeps_the_isolation_launcher_when_no_cgroup_exists(
    monkeypatch,
):
    monkeypatch.delenv("AEROBROWSE_CGROUP_ROOT", raising=False)

    command = worker_command({"id": "react"}, "http://127.0.0.1:1234")

    assert command[:3] == [
        "bash",
        str(ROOT / "scripts/run-portable-linux.sh"),
        "--",
    ]
