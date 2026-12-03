"""Describe the frozen policy's choices on the previously examined STAC menus."""

import json
import runpy
from pathlib import Path

from colonist_rl.planner import PlannerPolicy

HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parent / "v8-conditional-settlement/human"


def compare():
    archived = {
        p["id"]: p for p in json.loads((REFERENCE / "results.json").read_text())["positions"]
    }
    positions = []
    for split, source, view, human in runpy.run_path(str(REFERENCE / "score.py"))["roots"]():
        prior = archived[source["id"]]
        stock = PlannerPolicy().act(view)
        priced = PlannerPolicy(waiting_cost=True)
        selected = priced.act(view)
        decision = priced.waiting_cost_decision
        assert [stock.kind, stock.target] == prior["models"]["stock"]
        assert [human.kind, human.target] == prior["human"]
        assert any(a is selected for a in view.legal_actions)
        quote = decision["price"] if decision else None
        positions.append(
            {
                "id": source["id"],
                "split": split,
                "game": source["game_id"],
                "strict_public_prefix": source["strict_public_prefix"],
                "turn": view.context.turn_number,
                "human": [human.kind, human.target],
                "stock": [stock.kind, stock.target],
                "priced": [selected.kind, selected.target],
                "quoted": quote is not None,
                "card_margin": quote["margin"] if quote else None,
                "safety": prior["models"]["conditional"],
            }
        )
    assert len(positions) == len(archived)
    summary = {}
    for subset in ("all", "development", "holdout"):
        rows = [r for r in positions if subset == "all" or r["split"] == subset]
        summary[subset] = {
            "positions": len(rows),
            "games": len({r["game"] for r in rows}),
            "quotes": sum(r["quoted"] for r in rows),
            "changed": sum(r["stock"] != r["priced"] for r in rows),
            "agreement": {
                k: sum(r["human"] == r[k] for r in rows) for k in ("stock", "priced", "safety")
            },
            "human_bought_card": sum(r["human"][0] == "BUY_DEVELOPMENT_CARD" for r in rows),
            "human_card_predicted": sum(
                r["human"] == r["priced"] and r["human"][0] == "BUY_DEVELOPMENT_CARD" for r in rows
            ),
        }
    return {"summary": summary, "positions": positions}


if __name__ == "__main__":
    outcome = compare()
    print(json.dumps(outcome["summary"], indent=2))
    (HERE / "human.json").write_text(json.dumps(outcome, indent=2, allow_nan=False) + "\n")
