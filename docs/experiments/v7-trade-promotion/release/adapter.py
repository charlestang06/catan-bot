"""Exercise the unmodified JSettlers stdio worker on authentic stored positions."""

import argparse
import gzip
import importlib.util
import inspect
import json
from pathlib import Path
import subprocess
import sys

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
POSITION = "s2-league5-game1:ordinary:25"


def make_packets():
    # Reuse the original, independently published encoder. The worker under test
    # runs in a different process with its normal constructor and exact legal menu.
    old = (
        ROOT / "runs/v7-trade-promotion/prior/docs/experiments/trade-pass-value/package-adapter.py"
    )
    sys.path.insert(0, str(ROOT / "docs/experiments/second-tournament-replay"))
    spec = importlib.util.spec_from_file_location("prior_robot_encoder", old)
    source = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(source)
    with gzip.open(
        ROOT / "datasets/stac-decisions-v1/development/decisions.jsonl.gz", "rt"
    ) as stream:
        view = view_from_dict(
            next(r["observation"] for r in map(json.loads, stream) if r["id"] == POSITION)
        )
    packets = {
        name: source.packet(view, first, offers)
        for name, first, offers in (
            ("ordinary", 0, True),
            ("rotated", 2, True),
            ("closed", 0, False),
        )
    }
    for label in ("winning", "nonwinning"):
        root = ROOT / f"docs/experiments/finish-protected-pricing/{label}-root.json"
        packets[label] = source.packet(view_from_dict(json.loads(root.read_bytes())), 0, True)
    return packets


def response(packet):
    call = subprocess.run(
        [sys.executable, "-m", "colonist_rl.adapters.jsettlers"],
        input=json.dumps(packet) + "\n",
        capture_output=True,
        text=True,
        check=True,
    )
    reply = [int(x) for x in call.stdout.split()]
    if reply[0] == -1:
        assert packet[-2] and len(reply) == 12
    else:
        assert len(reply) == 1 and 0 <= reply[0] < len(packet[-3])
    return reply


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--check-encoder",
        action="store_true",
        help="Also verify the packets using the archived encoder and local source views",
    )
    args = parser.parse_args()
    assert Path(inspect.getfile(PlannerPolicy)).resolve().is_relative_to(args.source.resolve())
    with gzip.open(HERE / "robot-requests.json.gz", "rt") as stream:
        records = json.load(stream)
    packets = {name: row["packet"] for name, row in records.items()}
    if args.check_encoder:
        assert packets == json.loads(json.dumps(make_packets()))
    replies = {name: response(packet) for name, packet in packets.items()}
    sent, rotated = replies["ordinary"], replies["rotated"]
    assert (
        sent[0] == rotated[0] == -1 and (sent[1] + 2) % 4 == rotated[1] and sent[2:] == rotated[2:]
    )
    assert sent[2:] == [0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
    assert packets["closed"][-3][replies["closed"][0]][0] == "END_TURN"
    assert replies["winning"][0] >= 0
    winning_move = packets["winning"][-3][replies["winning"][0]][0]
    for name in ("closed", "winning", "nonwinning"):
        assert replies[name] == records[name]["protected"]
    assert replies["nonwinning"][0] == -1
    assert all(records[name]["protected"] == [0] for name in ("ordinary", "rotated"))
    args.output.write_text(
        json.dumps(
            dict(
                ordinary_position=POSITION,
                replies=replies,
                winning_move=winning_move,
                trade_identity=PlannerPolicy().trade_identity,
            ),
            indent=2,
        )
        + "\n"
    )
    print(PlannerPolicy().trade_identity, winning_move, sent)
