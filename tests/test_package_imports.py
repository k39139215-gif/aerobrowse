import subprocess
import sys


def test_runtime_import_does_not_initialize_browser_dependencies():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import aerobrowse.runtime; "
                "assert set(aerobrowse.__all__) <= set(dir(aerobrowse)); "
                "assert not {'playwright.sync_api', 'bs4', 'tiktoken'} & sys.modules.keys()"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr


def test_public_package_exports_preserve_class_identity():
    import aerobrowse
    from aerobrowse.fidelity import FidelityEngine
    from aerobrowse.pruner import SemanticPruner
    from aerobrowse.sdk import AeroBrowser
    from aerobrowse.turbo import TurboEngine

    expected = {
        "AeroBrowser": AeroBrowser,
        "FidelityEngine": FidelityEngine,
        "SemanticPruner": SemanticPruner,
        "TurboEngine": TurboEngine,
    }
    assert set(aerobrowse.__all__) == expected.keys()
    for name, cls in expected.items():
        assert getattr(aerobrowse, name) is cls


def test_static_engine_import_leaves_browser_runtime_unloaded():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; from aerobrowse.engine import AeroBrowser; "
                "browser = AeroBrowser(); browser.close(); "
                "assert 'playwright.sync_api' not in sys.modules; "
                "assert 'aerobrowse.fidelity' not in sys.modules"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
