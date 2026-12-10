"""Long-lived AeroBrowse worker for warm-session benchmark runs."""

from __future__ import annotations

import json
import sys
from typing import Any

from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy


def emit(value: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(value, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "fidelity"
    if mode not in {"auto", "fidelity"}:
        raise SystemExit("mode must be auto or fidelity")
    policy = NetworkPolicy(allow_networks=("127.0.0.1/32",))
    browser = AeroBrowser(default_mode=mode, policy=policy)
    emit({"ready": True, "engine": "aerobrowse-fidelity"})
    try:
        for line in sys.stdin:
            try:
                request = json.loads(line)
                if request.get("cmd") != "fetch" or not isinstance(
                    request.get("url"), str
                ):
                    emit({"success": False, "error": "Invalid fetch command"})
                    continue
                result = browser.fetch(
                    request["url"], force_fidelity=(mode == "fidelity")
                )
                emit(result)
            except (
                json.JSONDecodeError,
                KeyError,
                OSError,
                RuntimeError,
                TypeError,
                ValueError,
            ) as exc:
                emit({"success": False, "error": f"{type(exc).__name__}: {exc}"})
    finally:
        browser.close()


if __name__ == "__main__":
    main()
