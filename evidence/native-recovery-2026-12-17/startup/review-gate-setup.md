# Gate setup review

## Result

**ISSUES** for a fresh Linux gate setup. The authored source hashes match across the saved fixture exports, but the candidate export is missing generated fixture artifacts and the reference export has a broken node_modules symlink. No product or test source was changed in this review.

## Evidence

- Base commit checked: 4798b0dc2f620b336581d11687fd9cfc18d83505.
- /var/tmp/aero-native-recovery-20261218/candidate-source-verified is present, but it lacks all four generated inputs required by tests/compatibility/test_frameworks.py.
- /var/tmp/aero-native-final-20261218/source contains the four generated inputs. Their SHA-256 values are:
  - React 7c8c48ec94da25c4162ba7545232f7e699d96bb9c78552b5946ee5f0cd7beaf0.
  - Vue 02edbe468bf7d21fa96c75d22d71a38ee5cdb610835570c24e85a7e64150c72b.
  - Angular def68cf38006183f42bd7a2ebd56643bfcb21dfbaea7914d1d8e1cf2ea892d67.
  - Next build ID 36b9b0320d01e4c880f6fa79c8765eeb8fc8f5f882ca3094b690f3197565f5be.
- The source files that generate those artifacts match between candidate and reference exports for package.json, package-lock.json, build.mjs, the three framework app sources, and the Next app sources.
- The saved reference tests/compatibility/node_modules entry resolves to a temporary path that is no longer present. It cannot be used as a dependency source.
- The Linux runtime is present. The venv is /home/kartik/aerobrowse-linux/venv, Playwright Chromium is /home/kartik/aerobrowse-linux/ms-playwright/chromium-1255/chrome-linux64/chrome, and Rust toolchains are under /home/kartik/aerobrowse-linux/cargo-home and /home/kartik/aerobrowse-linux/rustup-home.
- The current native Rust unit log records 27 passed and 1 explicit ignored test. The prior full native recovery matrix and strict Rust gate are retained.

## Authoritative setup recipe

1. Start from a fresh clean export of the exact candidate source commit or working source under test. Do not use the broken node_modules symlink.
2. Verify the seven authored fixture source hashes above before copying generated outputs.
3. Reuse the four generated artifacts from /var/tmp/aero-native-final-20261218/source/tests/compatibility only after those source hashes match. Record the copied artifact hashes listed above.
4. Provide a real Linux Next dependency tree at tests/compatibility/node_modules or an equivalent copied dependency directory. The old temporary symlink target is absent. Do not run the Next tests until node_modules/next/dist/bin/next exists and is executable.
5. Run the static gate from evidence/head-to-head/validate.sh static <external-output>. Run the Rust gate from the same script with CARGO_HOME=/home/kartik/aerobrowse-linux/cargo-home, RUSTUP_HOME=/home/kartik/aerobrowse-linux/rustup-home, and CARGO_TARGET_DIR=/home/kartik/aerobrowse-linux/target.
6. Run the Python gate only through scripts/run-portable-linux.sh from the Linux export, with PYTHONPATH pointing at that export. Preserve the JUnit file and log outside the checkout.
7. Run native memory with benchmarks/phase2/native_memory.py and the existing SOAK-PROTOCOL.md values of 300 warmup seconds and 1,800 measured seconds. Keep all output external. The acceptance function requires 30 measured minute bins, 211 scheduled samples, complete PSS on every cycle, flat post-close resources, no survivors, and no wrapper cgroup.

## Old soak recovery

The previous interrupted soak is an incomplete attempt because it ended with a hangup before a final receipt. The later diagnostic runs retained raw samples, cleanup records, and zero survivors, but the shortened diagnostic is not the registered 30-minute gate. Rerun the registered protocol from a new frozen export after the compatibility and full gates pass.

## Confidence

0.97. Artifact presence, source-hash equality, binary hashes, scripts, and protocol thresholds were read directly. The dependency tree is unavailable in the inspected saved reference, so the Next startup gate cannot be honestly declared runnable yet.




