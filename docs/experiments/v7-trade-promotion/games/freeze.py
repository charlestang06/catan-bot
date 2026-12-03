"""Freeze physical layouts, native source identity, opponent pools and chance tapes."""

from functools import cache
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
EXPERIMENTS = STUDY.parent
ROOT = EXPERIMENTS.parents[1]
NATIVE = ROOT / "runs/v7-trade-promotion/native/src"
sys.path.insert(0, str(EXPERIMENTS / "second-tournament-replay"))
from continuations import encode, layout_hash, seed, sha, write_file
import colonist_rl
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner import PlannerPolicy
from colonist_rl.simulator import corrected_game

COMMIT = "a691c401256c738205284ade398be7f0abc2c775"
ENGINE = "ecf931181b9a65bb4116a2153fb78c16f1438e00"
PANELS = {"smoke": [199200900, 1], "development": [199201000, 16],
          "pilot": [199202000, 16], "confirmation": [199203000, 384]}
CHANCE = 199203993


@cache
def runtime():
    assert Path(colonist_rl.__file__).resolve() == NATIVE / "colonist_rl/__init__.py"
    files = {str(p.relative_to(NATIVE)): sha(p.read_bytes()) for p in sorted(NATIVE.rglob("*"))
             if p.is_file() and "__pycache__" not in p.parts}
    assert PlannerPolicy().identity == "public-planner-v7"
    engine = verify_engine_installation()
    assert engine["commit"] == ENGINE
    return dict(commit=COMMIT, engine=engine, files=files)


def old_layouts():
    names = ("trade-build-value/gameplay/boards.json", "trade-build-value/intervention/manifest.json",
             "trade-scorer-replay/boards.json", "trade-scorer-replay/price-ablation/boards.json",
             "trade-pass-value/gameplay/boards.json", "trade-pass-value/model/boards.json",
             "trade-pass-value/default/boards.json", "trade-pass-value/default/replication-boards.json",
             "trade-pass-value/holdout/boards.json")
    prior = set()
    for name in names:
        path = EXPERIMENTS / name
        if not path.exists():
            path = ROOT / "runs/v7-trade-promotion/prior/docs/experiments" / name
        data = json.loads(path.read_bytes())
        records = data.get("boards", data.get("jobs"))
        if isinstance(records, dict):
            records = records.values()
        prior.update(r["layout"] for r in records)
    for board in [199110900, *range(846105000, 846105016)]:
        prior.add(layout_hash(corrected_game().reset(board).board))
    return prior


def freeze():
    native = runtime()
    old = old_layouts()
    prior_n = len(old)
    boards = {}
    for panel, (start, count) in PANELS.items():
        for board in range(start, start + count):
            assert board not in boards
            layout = layout_hash(corrected_game().reset(board).board)
            assert layout not in old, board
            old.add(layout)
            roles = ["v7"] * 3 if board % 2 == 0 else ["v7", "ore_wheat_sheep", "port"]
            slots = []
            for seat in range(4):
                shift = (seat + board) % 3
                slots.append(dict(seat=seat, chance=seed(CHANCE, board, seat),
                                  clockwise=roles[shift:] + roles[:shift]))
            boards[board] = dict(panel=panel, layout=layout, slots=slots)
    assert len(boards) == 417
    return dict(chance_namespace=CHANCE, prior_layouts_checked=prior_n, native=native, boards=boards)


if __name__ == "__main__":
    data = encode(freeze()) + b"\n"
    path = HERE / "boards.json"
    if path.exists():
        assert path.read_bytes() == data, "frozen board book changed"
    write_file(path, data)
    print("Frozen board book", sha(data), flush=True)
