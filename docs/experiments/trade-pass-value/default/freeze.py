"""Seal default-target board assignments and authenticate the published v6 runtime."""
import hashlib
import json
import sys
import tarfile
from functools import cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RUNTIME = ROOT / "runs/trade-pass-value/default-target"
OLDER = HERE.parents[1]
sys.path.insert(0,str(OLDER / "second-tournament-replay"))
from continuations import encode, layout_hash, seed
import colonist_rl
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner import PlannerPolicy
from colonist_rl.simulator import corrected_game

PROTOCOL = json.loads((HERE / "protocol.json").read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@cache
def runtime():
    source = HERE / "planner-source.tar.gz"
    assert Path(colonist_rl.__file__).resolve().parent == RUNTIME / "src/colonist_rl"
    with tarfile.open(source, "r:gz") as tar:
        names = set()
        for entry in tar:
            if entry.isfile():
                path = RUNTIME / entry.name
                assert path.read_bytes() == tar.extractfile(entry).read(), path
                names.add(path)
        actual = {p for p in (RUNTIME / "src").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
        assert actual == names
    assert PlannerPolicy().identity == PROTOCOL["default_identity"]
    return dict(commit=PROTOCOL["default_commit"], archive_sha256=digest(source), files=len(names),
                policy=PlannerPolicy().identity, engine=verify_engine_installation())


def freeze():
    identity = runtime()
    previous = []
    for name in ("trade-build-value/gameplay/boards.json","trade-build-value/intervention/manifest.json",
                 "trade-scorer-replay/boards.json","trade-scorer-replay/price-ablation/boards.json"):
        previous.append(json.loads((OLDER / name).read_bytes())["boards"])
    old = {record["layout"] for group in previous for record in group.values()}
    seen_seeds = {int(key) for group in previous for key in group}
    boards = {}
    for panel, (start,count) in PROTOCOL["panels"].items():
        for board in range(start,start+count):
            assert board not in seen_seeds
            seen_seeds.add(board)
            layout = layout_hash(corrected_game(cache_observations=True).reset(board).board)
            assert layout not in old
            old.add(layout)
            roles = ["v6"]*3 if board % 2 == 0 else ["v6","ore_wheat_sheep","port"]
            slots = []
            for seat in PROTOCOL["seats"]:
                shift = (seat+board)%3
                slots.append(dict(seat=seat,chance=seed(PROTOCOL["chance_namespace"],board,seat),
                                  clockwise=roles[shift:]+roles[:shift]))
            boards[board] = dict(panel=panel,layout=layout,slots=slots)
    return dict(protocol_sha256=digest(HERE/"protocol.json"),runtime=identity,boards=boards)


if __name__ == "__main__":
    result = encode(freeze()) + b"\n"
    target = HERE / "boards.json"
    if target.exists() and target.read_bytes() != result:
        raise ValueError("Prospective default-target boards differ")
    target.write_bytes(result)
    print(digest(target))
