"""Run the Colonist adapter for a live game, referee seat, or saved replay."""

import argparse
import sys

from . import archive, autoplay, bridge, replay, seat, solo


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Use --play to attach to Chrome, or --play --help for live game options.",
    )
    commands = {
        "seat": seat.main,
        "replay": replay.main,
        "archive": archive.main,
        "browser": autoplay.main,
        "bridge": bridge.main,
        "solo": solo.main,
    }
    parser.add_argument("command", choices=commands)
    if args and args[0].startswith("-") and args[0] not in ("-h", "--help"):
        return solo.main(args)
    command = parser.parse_args(args[:1]).command
    return commands[command](args[1:])


if __name__ == "__main__":
    raise SystemExit(main())
