"""Isolated AeroBrowse Fidelity worker for the Obscura comparison harness."""

import json
import sys

from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m benchmarks.aerobrowse_worker URL")
    policy = NetworkPolicy(allow_networks=("127.0.0.1/32",))
    with AeroBrowser(default_mode="fidelity", policy=policy) as browser:
        result = browser.fetch(sys.argv[1], force_fidelity=True)
    print(json.dumps(result, ensure_ascii=False))
    if not result.get("success"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
