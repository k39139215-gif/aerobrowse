import subprocess

from benchmarks.provenance import source_metadata


def test_exported_source_has_explicit_missing_revision_and_content_hash(
    tmp_path, monkeypatch
):
    def missing_git(*args, **kwargs):
        raise subprocess.CalledProcessError(128, "git")

    monkeypatch.setattr(subprocess, "check_output", missing_git)
    (tmp_path / "aerobrowse").mkdir()
    source = tmp_path / "aerobrowse/example.py"
    source.write_text("first", encoding="utf-8")
    first = source_metadata(tmp_path)
    assert first["revision"] is None
    assert first["revision_status"] == "unavailable"
    assert first["source_files"] == 1
    source.write_text("second", encoding="utf-8")
    assert source_metadata(tmp_path)["source_sha256"] != first["source_sha256"]
