"""Benchmark provenance works in source exports and cross-platform worktrees."""

import hashlib
import subprocess
from pathlib import Path


def source_metadata(root: Path | None = None) -> dict:
    root = root or Path(__file__).resolve().parents[1]
    try:
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        revision = None
    digest = hashlib.sha256()
    sources = sorted(
        path
        for directory in ("aerobrowse", "rust_core/src", "benchmarks")
        for path in (root / directory).rglob("*")
        if path.is_file()
        and path.suffix in {".py", ".rs", ".js", ".json"}
        and "__pycache__" not in path.parts
    )
    for path in sources:
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return {
        "revision": revision,
        "revision_status": "available" if revision else "unavailable",
        "source_sha256": digest.hexdigest(),
        "source_files": len(sources),
    }
