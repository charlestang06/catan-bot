"""Archive the two verified production panels and their per-board game records."""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from analyze import ARMS, FIELDS, verified_games


def archive(panels, cache, destination):
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as bundle:
        for field in FIELDS:
            panel = panels / field
            _, results, games = verified_games(panel, cache)
            assert all("fork_roots" not in game for arm in ARMS for game in games[arm])
            for name in ("manifest.json", "results.json"):
                bundle.write(panel / name, f"panels/{field}/{name}")
            for key in sorted(set(results["artifacts"].values())):
                bundle.write(cache / f"{key}.json", f"cache/{key}.json")
    with ZipFile(destination) as bundle:
        assert bundle.testzip() is None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("panels", "cache", "destination"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    archive(args.panels, args.cache, args.destination)
