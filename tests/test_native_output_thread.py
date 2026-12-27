from pathlib import Path


def test_native_session_uses_stable_output_thread():
    source = Path("rust_core/src/native_browser.rs").read_text(encoding="utf-8")
    run_session = source[source.index("pub async fn run_session") :]
    assert "tokio::io::stdout()" not in run_session
    assert "aero-native-output" in source
