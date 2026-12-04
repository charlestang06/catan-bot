"""Print the unchanged, source-verified qualification result as portable JSON."""

import argparse
import json
from pathlib import Path

from qualify import qualify


def receipt(result):
    # The frozen bootstrap bound is a NumPy scalar. Its comparison is a
    # NumPy bool, which the standard JSON encoder cannot write directly.
    return {**result, "checks": {name: bool(passed) for name, passed in result["checks"].items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage")
    parser.add_argument("records", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--freeze-commit", required=True)
    args = parser.parse_args()
    result = qualify(args.stage, args.records, args.cache, freeze_commit=args.freeze_commit)
    print(json.dumps(receipt(result), indent=2, allow_nan=False))
    raise SystemExit(0 if result["qualified"] else 1)
