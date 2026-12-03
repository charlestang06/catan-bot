"""Freeze diagnostic boards and check physical independence across the trade panels."""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
EXPERIMENTS = STUDY.parent
sys.path.insert(0, str(EXPERIMENTS / "second-tournament-replay"))
from continuations import encode, identity, layout_hash, sha, write_file
from colonist_rl.simulator import corrected_game


def freeze():
    earlier = set()
    for name in ("trade-build-value/gameplay/boards.json", "trade-build-value/intervention/manifest.json",
                 "trade-scorer-replay/boards.json", "trade-scorer-replay/price-ablation/boards.json"):
        earlier.update(b["layout"] for b in json.loads((EXPERIMENTS / name).read_bytes())["boards"].values())
    panels = [
        (199103000, 96), (199104900, 1), (199104000, 24), (199105000, 192),
        (199106900, 1), (199106000, 16), (199107000, 64), (199109000, 128),
        (199108000, 64),
    ]
    seen = set()
    records = []
    for first, count in panels:
        for board in range(first, first + count):
            layout = layout_hash(corrected_game().reset(board).board)
            assert layout not in seen and layout not in earlier, board
            seen.add(layout)
            if first == 199108000:
                records.append(dict(board=board, seat=(board-first) % 4, layout=layout))
    return dict(identity=identity(), protocol_sha256=sha((STUDY / "protocol.json").read_bytes()),
                distinct_current_layouts_checked=len(seen), earlier_distinct_layouts_checked=len(earlier),
                tapes=2, boards=records)


if __name__ == "__main__":
    path = HERE / "boards.json"
    data = encode(freeze()) + b"\n"
    if path.exists() and path.read_bytes() != data:
        raise ValueError("existing diagnostic manifest differs")
    write_file(path, data)
    print(sha(data))
