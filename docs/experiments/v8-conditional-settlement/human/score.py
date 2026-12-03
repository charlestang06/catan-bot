"""Compare the three purchase rules at source-labeled human settlement/card choices."""

import argparse
import gzip
import json
import runpy
from collections import Counter
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import Action
from colonist_rl.planner import PlannerPolicy

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[3] / "datasets/stac-decisions-v1"
POLICY = runpy.run_path(str(HERE.parent / "policy/candidate.py"))
SITE, CARD = "BUILD_SETTLEMENT", "BUY_DEVELOPMENT_CARD"


def roots():
    for split in ("development", "holdout"):
        source = DATA / split
        with (
            gzip.open(source / "decisions.jsonl.gz", "rt") as ds,
            gzip.open(source / "labels.jsonl.gz", "rt") as ls,
        ):
            for row, label in zip(map(json.loads, ds), map(json.loads, ls), strict=True):
                assert row["id"] == label["id"]
                if row["kind"] != "ordinary" or not label["human_action"]:
                    continue
                v = view_from_dict(row["observation"])
                c = v.context
                if c.kind != "PLAY_TURN" or not c.has_rolled or c.free_roads:
                    continue
                if not {SITE, CARD} <= {a.kind for a in v.legal_actions}:
                    continue
                if all(
                    h >= a + b
                    for h, a, b in zip(
                        v.hand, PUBLIC_BUILD_COSTS[SITE], PUBLIC_BUILD_COSTS[CARD], strict=True
                    )
                ):
                    continue
                human = Action(**label["human_action"])
                assert human in v.legal_actions
                yield split, row, v, human


def trace_card(row):
    """Follow the exact alternative site through the remainder of the captured human game."""
    (target,) = row["legal_sites"]
    folder = DATA / row["split"]
    first_spend = None
    last_event = None
    past_card = False
    with (
        gzip.open(folder / "decisions.jsonl.gz", "rt") as ds,
        gzip.open(folder / "labels.jsonl.gz", "rt") as ls,
    ):
        for entry, label in zip(map(json.loads, ds), map(json.loads, ls), strict=True):
            assert entry["id"] == label["id"]
            if entry["id"] == row["id"]:
                past_card = True
                continue
            if not past_card or entry["game_id"] != row["game"] or entry["kind"] != "ordinary":
                continue
            view = view_from_dict(entry["observation"])
            last_event = {"id": entry["id"], "turn": view.context.turn_number}
            occupant = next((b.owner for b in view.buildings if b.vertex == target), None)
            act = Action(**label["human_action"]) if label["human_action"] else None
            if (
                first_spend is None
                and act
                and view.player_id == row["seat"]
                and act.kind in (SITE, CARD, "BUILD_ROAD", "BUILD_CITY")
            ):
                first_spend = {**last_event, "purchase": [act.kind, act.target]}
            if act and act.kind == SITE and act.target == target:
                occupant = view.player_id
            if occupant is not None:
                return {
                    "first_later_purchase": first_spend,
                    "occupied_by": occupant,
                    "occupied_at": last_event,
                }
    assert past_card
    return {"first_later_purchase": first_spend, "last_observed": last_event}


def score():
    rows = []
    for split, source, v, human in roots():
        conditional = POLICY["ConditionalCardPlanner"]()
        models = {
            "stock": PlannerPolicy(),
            "card": POLICY["CardFirstPlanner"](),
            "conditional": conditional,
        }
        moves = {name: policy.act(v) for name, policy in models.items()}
        assert all(any(move is a for a in v.legal_actions) for move in moves.values())
        rows.append(
            {
                "id": source["id"],
                "split": split,
                "turn": v.context.turn_number,
                "seat": v.player_id,
                "game": source["game_id"],
                "points": v.own_victory_points,
                "hand": list(v.hand),
                "strict_public_prefix": source["strict_public_prefix"],
                "legal_sites": [a.target for a in v.legal_actions if a.kind == SITE],
                "human": [human.kind, human.target],
                "models": {name: [move.kind, move.target] for name, move in moves.items()},
                "exact_human_agreement": {name: move == human for name, move in moves.items()},
                "forecast": conditional.opportunities[0]["forecast"]
                if conditional.opportunities
                else None,
            }
        )
    assert len(rows) == 47 and sum(r["human"][0] == CARD for r in rows) == 2
    for row in rows:
        if row["human"][0] == CARD:
            row["recorded_continuation"] = trace_card(row)
    summary = {}
    for split in ("development", "holdout", "all"):
        group = [r for r in rows if split == "all" or r["split"] == split]
        scope = [r for r in group if r["forecast"]]
        summary[split] = {
            "observations": len(group),
            "represented_boards": len({r["game"] for r in group}),
            "eligible_for_once_rule": len(scope),
            "recommended_cards": sum(r["forecast"]["accept"] for r in scope),
            "human": dict(Counter(r["human"][0] for r in group)),
            "human_when_conditional_buys": dict(
                Counter(r["human"][0] for r in scope if r["forecast"]["accept"])
            ),
            "exact_agreement": {
                name: sum(r["exact_human_agreement"][name] for r in group)
                for name in ("stock", "card", "conditional")
            },
        }
    return {"summary": summary, "positions": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    mode = parser.parse_args().mode
    report = score()
    path = HERE / "results.json"
    if mode == "run":
        path.write_text(json.dumps(report, indent=2) + "\n")
    else:
        assert report == json.loads(path.read_text())
    print(json.dumps(report["summary"]))
