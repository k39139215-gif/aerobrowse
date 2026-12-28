from pathlib import Path
import importlib.util

trace_path = Path(__file__).resolve().with_name('trace.py')
spec = importlib.util.spec_from_file_location('diagnostic_trace', trace_path)
trace = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(trace)
trace.run(
    Path('/var/tmp/aero-thread-fix-target/release/aerobrowse'),
    Path.home() / 'aerobrowse-linux/ms-playwright/chromium-1255/chrome-linux64/chrome',
    Path(__file__).resolve().parents[3],
    Path('/var/tmp/aero-thread-fix-smoke'),
    warmup=30,
    seconds=120,
)
