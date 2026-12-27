"""Export one clean committed checkout and retain a full external freeze."""

import argparse
import hashlib
import json
import subprocess
import tarfile
from datetime import UTC, datetime
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    output = args.output.resolve()
    if output.is_relative_to(root):
        raise ValueError("External output directory required")

    def git(*command):
        return subprocess.check_output(
            ["git", "-c", f"safe.directory={root.as_posix()}", *command], cwd=root
        )

    if git("status", "--porcelain=v1").strip():
        raise ValueError("Clean checkout required")
    output.mkdir(exist_ok=False)
    archive = output / "source.tar"
    names = git("ls-files", "-z").decode().strip("\0").split("\0")
    with tarfile.open(archive, "x") as bundle:
        for name in names:
            bundle.add(root / name, arcname=name, recursive=False)
    files = {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in names
    }
    sources = sorted(
        path
        for directory in ("aerobrowse", "rust_core/src", "benchmarks")
        for path in (root / directory).rglob("*")
        if path.is_file()
        and path.suffix in {".py", ".rs", ".js", ".json"}
        and "__pycache__" not in path.parts
    )
    digest = hashlib.sha256()
    for path in sources:
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    revision = git("rev-parse", "HEAD").decode().strip()
    frozen = {
        "revision": revision,
        "revision_status": "available",
        "commit": revision,
        "git_status": "clean",
        "source_sha256": digest.hexdigest(),
        "source_files": len(sources),
        "created_at": datetime.now(UTC).isoformat(),
        "files": files,
    }
    with (output / "freeze.json").open("x", encoding="utf-8") as stream:
        json.dump(frozen, stream, indent=2)
    print(json.dumps({key: value for key, value in frozen.items() if key != "files"}))


if __name__ == "__main__":
    main()
