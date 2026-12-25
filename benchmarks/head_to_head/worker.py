"""Minimal SDK stdio boundary. Each line requests a fresh navigation."""

import json
import sys

from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy

if __name__ == "__main__":
    mode = sys.argv[1]
    with AeroBrowser(
        default_mode="turbo" if mode in {"turbo-python", "turbo-native"} else mode,
        policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
    ) as browser:
        if mode == "turbo-native" and browser.turbo.backend != "rust-native":
            raise RuntimeError("The opt-in PyO3 Turbo backend did not load")
        if mode == "turbo-python" and browser.turbo.backend != "python":
            raise RuntimeError("The Python Turbo fallback backend did not load")
        for line in sys.stdin:
            print(json.dumps(browser.fetch(json.loads(line))), flush=True)
