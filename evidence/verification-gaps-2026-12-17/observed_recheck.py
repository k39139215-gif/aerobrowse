"""Test the access routes behind earlier labels without exposing secret values."""

import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = Path("C:/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed")
OUT = ROOT / "outputs/gap-claim-recheck-2026-12-17/recovered"
OUT.mkdir(exist_ok=False)
records = []


def probe(name, arguments):
    try:
        result = subprocess.run(arguments, cwd=REPO, capture_output=True, timeout=40, check=False)
        stdout, stderr, code = result.stdout, result.stderr, result.returncode
    except subprocess.TimeoutExpired:
        stdout, stderr, code = b"", b"Probe timed out after 40 seconds", None
    (OUT / (name + ".stdout")).write_bytes(stdout)
    (OUT / (name + ".stderr")).write_bytes(stderr)
    records.append(dict(name=name, arguments=arguments, exit=code,
                        stdout_sha256=hashlib.sha256(stdout).hexdigest(),
                        stderr_sha256=hashlib.sha256(stderr).hexdigest()))
    print(json.dumps({"probe":name,"exit":code}),flush=True)
    return stdout


head = probe("local-head", ["git", "-c", "safe.directory=" + REPO.as_posix(), "rev-parse", "HEAD"]).decode().strip()
assert len(head) == 40 and all(c in "0123456789abcdef" for c in head), "No valid local revision. Stop dependent probes."
probe("remote-commit", ["gh", "api", "repos/k39139215-gif/aerobrowse/commits/"+head, "--jq", "{sha:.sha}"])
probe("revision-workflows", ["gh", "api", "repos/k39139215-gif/aerobrowse/actions/runs",
      "-X","GET","-f","head_sha="+head,"-f","per_page=5",
      "--jq","{total_count, runs:[.workflow_runs[]|{id,head_sha,status,conclusion}]}"])
probe("evaluation-secret-metadata", ["gh","api","repos/k39139215-gif/aerobrowse/actions/secrets",
      "--jq",'{total_count, evaluation_secret_listed:([.secrets[].name] | index("OPENAI_API_KEY") != null)}'])
probe("evaluation-model-metadata", ["gh","api","repos/k39139215-gif/aerobrowse/actions/variables/AEROBROWSE_EVAL_MODEL",
      "--jq",'{name, value_present:(.value|length>0)}'])
result = {
    "observed_utc":datetime.now(UTC).isoformat(),
    "head":head,
    "local_environment_presence":{name:bool(os.environ.get(name)) for name in ("OPENAI_API_KEY","AEROBROWSE_EVAL_MODEL")},
    "secret_values_read":False,
    "probes":records,
    "limits_of_inference":[
        "A failed endpoint or missing commit applies only to that tested route and revision.",
        "Variable or secret metadata does not enumerate every usable provider, account or configuration source.",
        "No local SSH config is not proof that macOS access is impossible or unavailable everywhere.",
        "No browser or engine workload, remote write, dispatch, push or merge occurred.",
    ],
}
(OUT/"inspection.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8",newline="\n")
print(json.dumps({"output":str(OUT),"probes":len(records)}),flush=True)
