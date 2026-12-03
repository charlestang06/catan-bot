"""Score stock and frozen challenger independently on each reconstructed STAC purchase menu."""

import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

from candidate import ExpansionChoicePlanner

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import Action
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.public_turn_planner import _context_supported

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2] / "datasets/stac-decisions-v1"


def audit(split):
    part = DATA / split
    manifest = json.loads((part / "manifest.json").read_bytes())
    mapped = []
    for file in ("decisions.jsonl.gz", "labels.jsonl.gz"):
        raw = (part / file).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == manifest["file_sha256"][file]
        mapped.append(map(json.loads, gzip.decompress(raw).splitlines()))
    counts = Counter()
    changed = []
    board_ids = set()
    for decision, label in zip(*mapped, strict=True):
        assert decision["id"] == label["id"]
        if decision["kind"] != "ordinary":
            continue
        counts["ordinary_snapshots"] += 1
        data = decision["observation"]
        kinds = [a["kind"] for a in data["observation"]["legal_actions"]]
        if (
            "BUILD_SETTLEMENT" not in kinds
            or sum(kinds.count(k) for k in ("BUILD_CITY", "BUILD_SETTLEMENT")) < 2
        ):
            continue
        view = view_from_dict(data)
        if not _context_supported(view):
            continue
        counts["structural_menus"] += 1
        stock = PlannerPolicy().act(view)
        challenger = ExpansionChoicePlanner()
        selected = challenger.act(view)
        assert any(stock is a for a in view.legal_actions) and any(
            selected is a for a in view.legal_actions
        )
        if label["human_action"] is None:
            counts["unlabelled"] += 1
            continue
        actual = Action(**label["human_action"])
        assert actual in view.legal_actions
        board_ids.add(decision["game_id"])
        counts["labelled_menus"] += 1
        counts["strict_public_prefix"] += decision["strict_public_prefix"]
        counts["eligible_for_intervention"] += challenger.stats["eligible"]
        counts["stock_exact_action"] += actual == stock
        counts["challenger_exact_action"] += actual == selected
        if actual.kind == "BUILD_SETTLEMENT":
            counts["human_bought_a_settlement"] += 1
            counts["stock_exact_settlement"] += stock == actual
            counts["challenger_exact_settlement"] += selected == actual
        if stock != selected:
            assert len(challenger.decisions) == 1
            counts["changed"] += 1
            counts["changed_stock_exact"] += stock == actual
            counts["changed_challenger_exact"] += selected == actual
            choice = challenger.decisions[0]
            changed.append(
                {
                    "id": label["id"],
                    "actual": [actual.kind, actual.target],
                    "stock": [stock.kind, stock.target],
                    "challenger": [selected.kind, selected.target],
                    "stock_wait": choice["stock"]["mean_wait"],
                    "challenger_wait": choice["selected"]["mean_wait"],
                }
            )
    return {
        "boards_in_split": len(manifest["games"]),
        "boards_with_labelled_menus": sorted(board_ids),
        "counts": dict(counts),
        "changed": changed,
        "data_hashes": manifest["file_sha256"],
    }


if __name__ == "__main__":
    results = {split: audit(split) for split in ("development", "holdout")}
    print(json.dumps(results, indent=2))
