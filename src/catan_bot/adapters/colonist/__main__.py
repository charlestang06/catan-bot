"""Run the Colonist adapter for a referee seat or a saved replay."""

import argparse
import sys

from . import autoplay, replay, seat, solo


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description=__doc__)
    commands = {
        "seat": seat.main,
        "replay": replay.main,
        "browser": autoplay.main,
        "solo": solo.main,
    }
    parser.add_argument("command", choices=commands)
    command = parser.parse_args(args[:1]).command
    return commands[command](args[1:])


if __name__ == "__main__":
    raise SystemExit(main())
