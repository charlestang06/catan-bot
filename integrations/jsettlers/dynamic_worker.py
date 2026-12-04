"""Run the dynamic desktop worker against the separately frozen V9 replay package."""

import json
import os
import sys
from pathlib import Path

import colonist_rl
import colonist_rl.adapters

# Archived replay runs snapshot the market code and use the release's original
# parser and policy. Ordinary desktop games load the installed adapter directly.
overlay = Path(__file__).resolve().parents[2] / "src" / "colonist_rl"
for package, path in ((colonist_rl, overlay), (colonist_rl.adapters, overlay / "adapters")):
    if str(path) not in package.__path__:
        package.__path__.append(str(path))

from colonist_rl.adapters.jsettlers import _Session
from colonist_rl.adapters.jsettlers_market import DesktopMarketPolicy


def main():
    os.environ["CATAN_PRACTICE_OPPONENT"] = "v9"
    worker = DesktopMarketPolicy(_Session())
    for line in sys.stdin:
        print(*worker.choose(json.loads(line)), flush=True)


if __name__ == "__main__":
    main()
