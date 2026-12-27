from pathlib import Path
import importlib.util

trace_path = Path('/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed/evidence/native-recovery-2026-12-17/thread-diagnostic/trace.py')
spec = importlib.util.spec_from_file_location('diagnostic_trace', trace_path)
trace = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(trace)
trace.run(
    Path('/var/tmp/aero-thread-fix-target/release/aerobrowse'),
    Path('/home/kartik/aerobrowse-linux/ms-playwright/chromium-1255/chrome-linux64/chrome'),
    Path('/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed'),
    Path('/var/tmp/aero-thread-fix-smoke'),
    warmup=30,
    seconds=120,
)
