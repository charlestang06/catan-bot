"""Freeze fresh boards and cyclic hard-pool assignments before fitting the gate."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
EXPERIMENTS = HERE.parents[1]
sys.path.insert(0, str(EXPERIMENTS / "second-tournament-replay"))
from colonist_rl.simulator import corrected_game
from continuations import encode, identity, layout_hash, seed, write_file

PANELS = {"smoke": (199104900, 1), "pilot": (199104000, 24), "confirmation": (199105000, 192)}
EARLIER = ("trade-build-value/gameplay/boards.json", "trade-build-value/intervention/manifest.json",
           "trade-scorer-replay/boards.json", "trade-scorer-replay/price-ablation/boards.json")


def freeze():
    seen, previous = set(), set()
    for name in EARLIER:
        rows = json.loads((EXPERIMENTS / name).read_bytes())["boards"]
        seen.update(rows)
        previous.update(s["layout"] for s in rows.values())
    out = {}
    for panel,(first,count) in PANELS.items():
        for board in range(first,first+count):
            layout = layout_hash(corrected_game().reset(board).board)
            assert str(board) not in seen and layout not in previous
            seen.add(str(board))
            previous.add(layout)
            roles = ["planner"]*3 if board%2 == 0 else ["planner", "ore_wheat_sheep", "port"]
            slots = []
            for seat in range(4):
                i = (board + seat) % 3
                slots.append(dict(seat=seat, clockwise=roles[i:]+roles[:i], chance=seed(199105932,board,seat)))
            out[str(board)] = dict(layout=layout, panel=panel, slots=slots)
    return dict(baseline=identity(), previous_manifests=EARLIER, boards=out)


if __name__ == "__main__":
    path = HERE / "boards.json"
    raw = encode(freeze()) + b"\n"
    if path.is_file() and path.read_bytes() != raw:
        raise ValueError("frozen layout or assignment changed")
    write_file(path, raw)
    print(hashlib.sha256(raw).hexdigest(), path)
