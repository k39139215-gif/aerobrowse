"""Archive the completed M2 run without executing any engine workload."""

import argparse
import hashlib
import json
import platform
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

import psutil


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def preserve(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        assert sha(source) == sha(target), (source, target)
    else:
        shutil.copy2(source, target)


def capture(run, evidence, registration):
    destination = evidence / "m2"
    sources = sorted(
        p
        for p in (run / "source/experiments/engine_spike").iterdir()
        if p.is_file() and p.suffix in {".py", ".js", ".c"}
    )
    source_manifest = []
    repository = evidence.parents[1]
    for source in sources:
        relative = source.relative_to(run / "source")
        target = destination / "source-snapshot" / relative
        preserve(source, target)
        local = repository / relative
        normalized_equal = source.read_bytes().replace(
            b"\r\n", b"\n"
        ) == local.read_bytes().replace(b"\r\n", b"\n")
        assert normalized_equal, str(relative)
        source_manifest.append(
            {
                "path": relative.as_posix(),
                "linux_sha256": sha(source),
                "checkout_sha256": sha(local),
                "byte_equal": sha(source) == sha(local),
                "equal_after_crlf_normalization": normalized_equal,
            }
        )
    receipts = sorted(p for p in (run / "m2").iterdir() if p.is_file())
    receipts += [
        run / name
        for name in (
            "m2.exit",
            "m2-driver.txt",
            "build-host-final.txt",
            "pre-matrix-checks.txt",
        )
    ]
    for source in receipts:
        preserve(source, destination / source.name)
    completion = datetime.fromtimestamp((run / "m2/summary.json").stat().st_mtime, UTC)
    observed = []
    errors = []
    for process in psutil.process_iter(["pid", "ppid", "name", "cmdline"]):
        try:
            command = process.info["cmdline"] or []
            if any(
                token
                in {
                    "experiments.engine_spike.matrix",
                    "experiments.engine_spike.compare_engines",
                    str(run / "quickjs-probe"),
                }
                or token.endswith(("/run-engine-m2.sh", "/run-engine-comparison.sh"))
                for token in command
            ):
                observed.append(process.info)
        except psutil.NoSuchProcess:
            continue
        except psutil.Error as exc:
            errors.append({"pid": process.pid, "error": type(exc).__name__})
    cgroups = [
        str(path) for path in Path("/sys/fs/cgroup").glob("aerobrowse-portable-check-*")
    ]
    assert not observed and not cgroups and not errors, (observed, cgroups, errors)
    files = {}
    for path in sorted(p for p in run.iterdir() if p.is_file()) + receipts:
        files[path.relative_to(run).as_posix()] = {
            "bytes": path.stat().st_size,
            "sha256": sha(path),
            "mtime_ns": path.stat().st_mtime_ns,
        }
    result = {
        "captured_utc": datetime.now(UTC).isoformat(),
        "run_root": str(run),
        "python": sys.version,
        "platform": platform.platform(),
        "original_files": files,
        "experiment_sources": source_manifest,
        "timebox": {
            "registered_commit": "974416b3c071ef7c1d9821a6e7f0a8b745027126",
            "registered_utc": registration.isoformat(),
            "m2_summary_written_utc": completion.isoformat(),
            "elapsed_wall_minutes": (completion - registration).total_seconds() / 60,
            "active_minutes": None,
            "active_time_tracking": "not instrumented",
            "registered_active_limit_minutes": 90,
        },
        "cleanup": {
            "matching_processes": observed,
            "wrapper_cgroups": cgroups,
            "observation_errors": errors,
            "scope": "one post-run observation, not 200 lifecycle cycles",
        },
    }
    target = destination / "capture.json"
    with target.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(
        json.dumps(
            {
                "archived_receipts": len(receipts),
                "experiment_sources": len(sources),
                "elapsed_wall_minutes": result["timebox"]["elapsed_wall_minutes"],
                "cleanup": result["cleanup"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("registration", type=datetime.fromisoformat)
    arguments = parser.parse_args()
    capture(arguments.run, arguments.evidence, arguments.registration)
