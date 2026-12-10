"""Best-effort cleanup guarantees for Fidelity browser resources."""

from pathlib import Path
from tempfile import TemporaryDirectory

from aerobrowse.fidelity import FidelityEngine


def test_close_continues_after_resource_cleanup_failure(tmp_path):
    engine = FidelityEngine()
    closed = []

    class BrokenContext:
        def cookies(self):
            raise RuntimeError("simulated cookie snapshot failure")

        def close(self):
            closed.append("context")
            raise RuntimeError("simulated context teardown failure")

    class Browser:
        def close(self):
            closed.append("browser")

    class Playwright:
        def stop(self):
            closed.append("playwright")

    engine.current_context = BrokenContext()
    engine.browser = Browser()
    engine.playwright = Playwright()
    engine.launcher.directory = TemporaryDirectory(
        prefix="aero-cleanup-test-", dir=tmp_path
    )
    launcher_path = Path(engine.launcher.directory.name)

    engine.close()

    assert closed == ["context", "browser", "playwright"]
    assert not launcher_path.exists()
    assert engine.current_context is None
    assert engine.browser is None
    assert engine.playwright is None
    assert engine.current_page is None
    assert engine.launcher.directory is None

    # Repeated close remains safe after partial teardown.
    engine.close()
