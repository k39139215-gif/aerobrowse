"""Build only our bridge against the separately downloaded QuickJS library."""

import subprocess
from pathlib import Path

RUN = Path("/var/tmp/aero-engine-spike-20261216")
HERE = Path(__file__).resolve().parent

(HERE / "build").mkdir(exist_ok=True)
for flags, output in (
    (["-shared", "-fPIC"], HERE / "build" / "libaeroquickjs.so"),
    (["-DAERO_PROBE"], RUN / "quickjs-probe"),
):
    subprocess.run(
        [
            "cc",
            "-O2",
            "-Wall",
            "-Wextra",
            *flags,
            "-I" + str(RUN / "quickjs-2026-06-04"),
            str(HERE / "quickjs_host.c"),
            str(RUN / "libquickjs.a"),
            "-lm",
            "-ldl",
            "-lpthread",
            "-o",
            str(output),
        ],
        check=True,
    )
