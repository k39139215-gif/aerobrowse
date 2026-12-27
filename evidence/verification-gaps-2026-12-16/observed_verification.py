"""Bind gap diagnostics to current source and summarize retained failures."""

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

repo = Path("C:/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed")
out = repo / "evidence/verification-gaps-2026-12-16"
inspection = json.loads((out / "inspection.json").read_text())
source_root = inspection["linux_source_root"]
script = (
    "import hashlib,json;from pathlib import Path;root=Path('.');"
    "paths=sorted(p for directory in ('aerobrowse','tests','benchmarks','examples') "
    "for p in (root/directory).rglob('*.py'));"
    "print(json.dumps({p.as_posix():hashlib.sha256(p.read_bytes().replace(bytes((13,10)),bytes((10,)))).hexdigest() for p in paths},indent=2))"
)
# Pass ordinary Python source as a subprocess argument. No shell interpolation.
result = subprocess.run(
    ["wsl.exe", "-d", "Ubuntu", "--cd", source_root, "--exec",
     "/home/kartik/aerobrowse-linux/venv/bin/python", "-c", script],
    cwd=repo, capture_output=True, check=True,
)
manifest = json.loads(result.stdout)
assert manifest
for relative, expected in manifest.items():
    actual = hashlib.sha256((repo / relative).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert actual == expected, relative
inspection_hashes = 0
for record in inspection["commands"]:
    for stream in ("stdout", "stderr"):
        path = out / (record["name"] + "." + stream)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == record[stream + "_sha256"]
        inspection_hashes += 1
ruff = json.loads((out / "expanded-ruff.stdout").read_bytes())
format_text = (out / "expanded-format.stdout").read_text()
format_paths = sorted(set(re.findall(r"--> ([^:\n]+\.py):", format_text)))
mypy_text = (out / "expanded-mypy.stdout").read_text()
mypy_errors = [line for line in mypy_text.splitlines() if ": error:" in line]
assert len(ruff) == 6
assert len(format_paths) == 12
assert len(mypy_errors) == 17
assert len({line.split(":")[0] for line in mypy_errors}) == 5
assert "12 files would be reformatted, 134 files already formatted" in format_text
source = json.loads((out / "linux-source.stdout").read_bytes())["source"]
assert source == json.loads((repo / "evidence/engine-spike/m2/summary.json").read_bytes())["source"]
hosted = json.loads((out / "hosted-head.stdout").read_bytes())
assert hosted["status"] == "422"
versions = subprocess.check_output(["wsl.exe","-d","Ubuntu","--exec","/home/kartik/aerobrowse-linux/venv/bin/python","-c","import importlib.metadata as m,json;print(json.dumps({n:m.version(n) for n in ('ruff','mypy')}))"])
verified = {
    "inspection_receipt_hashes_verified": inspection_hashes,
    "linux_python_sources_compared": len(manifest),
    "comparison": "Equal after CRLF normalization across the declared diagnostic scope",
    "source": source,
    "versions": json.loads(versions),
    "expanded_ruff": {"findings": len(ruff), "files": sorted({row["filename"].removeprefix(source_root + "/") for row in ruff})},
    "expanded_format": {"unformatted_files": len(format_paths), "already_formatted_files": 134, "files": format_paths},
    "expanded_mypy": {"errors":len(mypy_errors),"files":sorted({line.split(":")[0] for line in mypy_errors}),"source_files_checked":29},
    "hosted_commit_available":False,
    "no_workload_run":True,
}
(out / "source-manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
(out / "verification.json").write_text(json.dumps(verified,indent=2)+"\n")
shutil.copyfile(Path(__file__).with_name("inspect-verification-gaps.py"),out / "observed_inspection.py")
shutil.copyfile(__file__,out / "observed_verification.py")
print(json.dumps(verified,indent=2))
