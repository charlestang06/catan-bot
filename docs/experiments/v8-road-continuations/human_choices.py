"""Compare frozen players' first actions with each recorded human action on the same menu."""

import argparse
import gzip
import hashlib
import json
import sys
from dataclasses import asdict
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "award"), str(HERE / "purchases")]
from chooser import PurchaseActor
from ledger import LedgerRetention
from policy import RetentionPolicy


def action_data(move):
    return json.loads(json.dumps(asdict(move)))


def evaluate():
    human = HERE / "humans/decisions.json"
    source = json.loads(human.read_bytes())
    rows = []
    for split in ("development", "holdout"):
        index = {}
        for label, cases in (
            ("purchase", source[split]["purchases"]),
            (
                "award",
                [
                    r
                    for r in source[split]["roads"]
                    if not r["already_holder"] and len(r["next_extensions"]) > 1
                ],
            ),
        ):
            for r in cases:
                index.setdefault((r["game"], r["index"]), []).append((label, r))
        root = HERE.parents[2] / "datasets/stac-decisions-v1" / split
        with (
            gzip.open(root / "decisions.jsonl.gz", "rt") as decisions,
            gzip.open(root / "labels.jsonl.gz", "rt") as labels,
        ):
            for row, action in zip(
                map(json.loads, decisions), map(json.loads, labels), strict=True
            ):
                assert row["id"] == action["id"]
                if row["kind"] != "ordinary":
                    continue
                for family, case in index.get((row["game_id"], row["event_index"]), ()):
                    v = view_from_dict(row["observation"])
                    assert (v.context.version, v.player_id) == (case["version"], case["seat"])
                    human_move = action["human_action"]
                    if human_move is None:
                        assert action["human_action_kind"] == "COMPOUND_MARITIME_TRADE"
                    else:
                        assert human_move in [action_data(a) for a in v.legal_actions]
                    result = {
                        "group": family,
                        "split": split,
                        "game": case["game"],
                        "turn": case["turn"],
                        "version": case["version"],
                        "strict": case["strict"],
                        "human": human_move,
                        "human_action_kind": action["human_action_kind"],
                        "actions": {},
                    }
                    if family == "purchase":
                        result["observed_purchase"] = case["choice"]
                    actors = {
                        "stock": PlannerPolicy(),
                        **(
                            {"purchases": PurchaseActor()}
                            if family == "purchase"
                            else {"award": RetentionPolicy(), "ledger": LedgerRetention()}
                        ),
                    }
                    for name, actor in actors.items():
                        move = actor.act(v)
                        assert any(a is move for a in v.legal_actions)
                        result["actions"][name] = action_data(move)
                    rows.append(result)
    counts = {}
    for family, arms in [("purchase", ("purchases",)), ("award", ("award", "ledger"))]:
        for split in ("all", "development", "holdout"):
            group = [r for r in rows if r["group"] == family and split in ("all", r["split"])]
            counts[f"{family}/{split}"] = {
                "decisions": len(group),
                "single_action_labels": sum(r["human"] is not None for r in group),
                "games": len({r["game"] for r in group}),
                "exact_matches": {
                    a: sum(r["actions"][a] == r["human"] for r in group) for a in ("stock", *arms)
                },
                "deviations_from_stock": {
                    a: sum(r["actions"][a] != r["actions"]["stock"] for r in group) for a in arms
                },
            }
    assert counts["purchase/all"]["decisions"] == 11 and counts["award/all"]["decisions"] == 15
    return {
        "selection_sha256": hashlib.sha256(human.read_bytes()).hexdigest(),
        "counts": counts,
        "decisions": rows,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    result = evaluate()
    out = HERE / "human-choices.json"
    if args.mode == "run":
        out.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(out.read_bytes())
    print(result["counts"])


if __name__ == "__main__":
    main()
