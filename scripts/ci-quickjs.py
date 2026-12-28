"""Build the engine-spike test bridge in a fresh CI runner's temp directory."""

import hashlib
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

# Match the archive recorded in evidence/engine-spike/m2/capture.json.
version = "2026-06-04"
digest = "b376e839b322978313d929fd20663b11ba58b75df5a46c126dd19ea2fa70ad2a"
bridge = Path(__file__).resolve().parents[1] / "experiments/engine_spike/quickjs_host.c"
work = Path(tempfile.mkdtemp(dir=os.environ["RUNNER_TEMP"]))
archive = work / f"quickjs-{version}.tar.xz"
subprocess.run(
    [
        "curl",
        "--fail",
        "--retry",
        "3",
        "--output",
        str(archive),
        f"https://bellard.org/quickjs/{archive.name}",
    ],
    check=True,
)
if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
    raise ValueError("QuickJS archive checksum mismatch")
with tarfile.open(archive) as source:
    source.extractall(work, filter="data")

windows = sys.platform == "win32"
library = work / ("aeroquickjs.dll" if windows else "libaeroquickjs.so")
subprocess.run(
    [
        "gcc",
        "-shared",
        "-O2",
        "-D_GNU_SOURCE",
        f'-DCONFIG_VERSION="{version}"',
        "-I.",
        str(bridge),
        "quickjs.c",
        "dtoa.c",
        "cutils.c",
        "libregexp.c",
        "libunicode.c",
        *(["-static"] if windows else ["-fPIC", "-ldl"]),
        "-lm",
        "-lpthread",
        "-o",
        str(library),
    ],
    cwd=work / f"quickjs-{version}",
    check=True,
)
with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env:
    print(f"AEROBROWSE_SPIKE_LIBRARY={library}", file=env)
