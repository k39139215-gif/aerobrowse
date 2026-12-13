"""Minimal SDK stdio boundary. Each line requests a fresh navigation."""

import json
import sys

from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy

if __name__ == "__main__":
    with AeroBrowser(
        default_mode=sys.argv[1], policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        for line in sys.stdin:
            print(json.dumps(browser.fetch(json.loads(line))), flush=True)
