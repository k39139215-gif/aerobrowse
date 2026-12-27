"""Collect read-only gap diagnostics without starting browser or engine workloads."""

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO = Path("C:/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed")
OUT = REPO / "evidence/verification-gaps-2026-12-16"
OUT.mkdir(exist_ok=False)
SOURCE = "/var/tmp/aero-verification-20261216/after"
PYTHON = "/home/kartik/aerobrowse-linux/venv/bin/python"
records = []


def run(name, command, timeout=90):
    result = subprocess.run(
        command, cwd=REPO, capture_output=True, timeout=timeout, check=False
    )
    (OUT / (name + ".stdout")).write_bytes(result.stdout)
    (OUT / (name + ".stderr")).write_bytes(result.stderr)
    record = {
        "name": name,
        "command": command,
        "exit": result.returncode,
        "stdout_sha256": hashlib.sha256(result.stdout).hexdigest(),
        "stderr_sha256": hashlib.sha256(result.stderr).hexdigest(),
    }
    records.append(record)
    return result


head = run("local-head", ["git", "rev-parse", "HEAD"]).stdout.decode().strip()
run("local-product-diff", ["git", "diff", "--exit-code", "3e76a45", "--", "aerobrowse", "rust_core", "benchmarks", "tests", "scripts", "pyproject.toml", "uv.lock", ".github"])
run("hosted-head", ["gh", "api", "repos/k39139215-gif/aerobrowse/commits/" + head])
run("hosted-runs", ["gh", "api", "repos/k39139215-gif/aerobrowse/actions/runs", "-X", "GET", "-f", "per_page=5", "--jq", ".workflow_runs | map({id,head_sha,status,conclusion,name,html_url})"])
run("wsl-distributions", ["wsl.exe", "--list", "--quiet"])
run("wsl-kernel", ["wsl.exe", "-d", "Ubuntu", "--exec", "uname", "-s"])

source_probe = (
    "import json,sys;from pathlib import Path;"
    "sys.path.insert(0,'.');from benchmarks.provenance import source_metadata;"
    "print(json.dumps({'source':source_metadata(),'python':sys.version}))"
)
run("linux-source", ["wsl.exe", "-d", "Ubuntu", "--cd", SOURCE, "--exec", PYTHON, "-c", source_probe])
scopes = ["aerobrowse", "tests", "benchmarks", "examples"]
prefix = ["wsl.exe", "-d", "Ubuntu", "--cd", SOURCE, "--exec", PYTHON, "-m"]
lint = run("expanded-ruff", [*prefix, "ruff", "check", "--no-cache", "--output-format=json", *scopes])
run("expanded-format", [*prefix, "ruff", "format", "--check", "--no-cache", *scopes])
run("expanded-mypy", [*prefix, "mypy", "benchmarks", "--cache-dir=/tmp/aero-gap-audit-mypy-20261216", "--explicit-package-bases", "--follow-imports=silent", "--ignore-missing-imports", "--check-untyped-defs", "--no-color-output", "--show-error-codes"], timeout=150)
ssh = Path.home() / ".ssh"
environment = {
    "observed_utc": datetime.now(UTC).isoformat(),
    "local_revision": head,
    "scope": "Read-only diagnostics and bounded access inspection. No workloads, external writes, credential requests, push or merge.",
    "local_ssh_entry_names": sorted(path.name for path in ssh.iterdir()) if ssh.exists() else [],
    "ssh_config_present": (ssh / "config").exists(),
    "model_evaluation_configuration_present": {name: bool(os.environ.get(name)) for name in ("OPENAI_API_KEY", "AEROBROWSE_EVAL_MODEL")},
    "values_inspected_or_saved": False,
    "remote_host_variable_names": sorted(name for name in os.environ if any(part in name for part in ("MACOS", "DARWIN", "REMOTE_HOST", "SSH_HOST"))),
    "diagnostic_scope": scopes,
    "linux_source_root": SOURCE,
    "ruff_findings": len(json.loads(lint.stdout)),
    "commands": records,
}
(OUT / "inspection.json").write_text(json.dumps(environment, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"output":str(OUT),"head":head,"ruff_findings":environment["ruff_findings"],"commands":[{"name":r["name"],"exit":r["exit"]} for r in records]},indent=2))
