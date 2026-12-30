"""Check the runtime embedded in the native browser against the Python package."""

import re
from pathlib import Path

from aerobrowse.actions import INSTALL


def test_native_and_python_package_identical_runtime():
    source = Path(__file__).resolve().parents[1] / "rust_core/src/native_browser.rs"
    runtime = re.search(
        r'const ACTION_RUNTIME: &str = include_str!\("([^"]+)"\)',
        source.read_text(encoding="utf-8"),
    )
    assert runtime is not None
    assert (source.parent / runtime[1]).read_text(encoding="utf-8") == INSTALL
