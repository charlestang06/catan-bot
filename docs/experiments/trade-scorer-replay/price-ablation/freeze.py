"""Freeze disjoint public boards, source identity, and the development comparator."""
import hashlib
import json
from pathlib import Path

from colonist_rl.simulator import corrected_game
from continuations import identity, layout_hash, seed
from evaluate_choice import size_prior
from train_choice import DATA, DEV_GAMES, read_proposals

HERE = Path(__file__).resolve().parent
REPLAY = HERE.parent
SOURCES = ("protocol.json", "ranking.py", "freeze.py", "run.py", "../learned_trade.py",
           "../learned-choice.json", "../gameplay.py", "../evaluate_choice.py", "../train_choice.py",
           "../../second-tournament-replay/continuations.py", "../model-lock.json")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest():
    protocol = json.loads((HERE / "protocol.json").read_text())
    original = json.loads((REPLAY / "boards.json").read_text())
    weights = json.loads((REPLAY / "learned-choice.json").read_text())
    identity_check = identity()
    assert identity_check == original["baseline"]
    lock = json.loads((REPLAY / "model-lock.json").read_text())
    for name, sha in lock["inference_files"].items():
        assert digest(REPLAY / name) == sha
    dev = read_proposals(DATA / "development")
    assert {r.game for r in dev} == set(DEV_GAMES)
    masses = size_prior(dev)
    assert {size: n+1 for size, n in enumerate(weights["in_domain_paid_card_counts_by_size"], 1)} == masses
    prior_layouts = {v["layout"] for v in original["boards"].values()}
    assignments = {}
    first = protocol["first_board"]
    for board in [protocol["smoke"], *range(first, first + protocol["n_boards"])]:
        layout = layout_hash(corrected_game(cache_observations=True).reset(board).board)
        assert str(board) not in original["boards"] and layout not in prior_layouts
        prior_layouts.add(layout)
        roles = ["planner" if board % 2 else "heuristic", "ore_wheat_sheep", "port"]
        slots = []
        for seat in protocol["seats"]:
            offset = (board+seat) % 3
            slots.append({"seat": seat, "chance": seed(protocol["chance_namespace"], board, seat),
                          "clockwise": roles[offset:] + roles[:offset]})
        assignments[str(board)] = {"panel": "smoke" if board == protocol["smoke"] else "panel",
                                   "layout": layout, "slots": slots}
    return {"sources": {s: digest(HERE/s) for s in SOURCES},
            "baseline": identity_check, "development_size_masses": masses,
            "development_manifest": digest(DATA / "development" / "manifest.json"),
            "boards": assignments}


if __name__ == "__main__":
    content = json.dumps(manifest(), indent=2) + "\n"
    target = HERE / "boards.json"
    if target.exists() and target.read_text() != content:
        raise ValueError("refusing to overwrite a frozen manifest")
    target.write_text(content)
