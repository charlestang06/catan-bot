"""Pin public boards, lineups and chance tapes before running any arm."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
EXPERIMENTS = STUDY.parent
REPO = EXPERIMENTS.parents[1]
PREVIOUS = EXPERIMENTS / "trade-scorer-replay"
NATIVE = EXPERIMENTS / "second-tournament-replay"
sys.path.insert(0, str(NATIVE))

from colonist_rl.simulator import corrected_game
from continuations import identity, layout_hash, seed


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest():
    protocol = json.loads((HERE / "protocol.json").read_text())
    previous = [json.loads(path.read_text()) for path in
                [PREVIOUS / "boards.json", PREVIOUS / "price-ablation/boards.json"]]
    layouts = {spec["layout"] for trial in previous for spec in trial["boards"].values()}
    seen = {board for trial in previous for board in trial["boards"]}
    boards = {}
    for panel, (first, count) in protocol["panels"].items():
        for board in range(first, first + count):
            layout = layout_hash(corrected_game(cache_observations=True).reset(board).board)
            assert layout not in layouts and str(board) not in seen
            layouts.add(layout)
            seen.add(str(board))
            roles = ["planner"] * 3 if board % 2 == 0 else ["planner", "ore_wheat_sheep", "port"]
            slots = []
            for seat in protocol["seats"]:
                offset = (board + seat) % 3
                slots.append(dict(seat=seat, chance=seed(protocol["chance_namespace"], board, seat),
                                  clockwise=roles[offset:] + roles[:offset]))
            names = list(protocol["arms"])
            if panel == "confirmation" and board - first >= protocol["terms_confirmation_boards"]:
                names.remove("terms")
            boards[str(board)] = {"layout": layout, "panel": panel, "arms": names, "slots": slots}
    return {"baseline": identity(), "protocol_sha256": digest(HERE / "protocol.json"),
            "freeze_sha256": digest(Path(__file__)), "boards": boards}


if __name__ == "__main__":
    target = HERE / "boards.json"
    raw = json.dumps(manifest(), separators=(",", ":")) + "\n"
    if target.exists() and target.read_text() != raw:
        raise ValueError("computed manifest differs from sealed boards")
    target.write_text(raw)
    print(digest(target), target.name)
