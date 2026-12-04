"""Play the other legal purchase on the first native-forecast board where all acted alike."""

import argparse
import gzip
import json

import study
from baseline import HERE, dump, encode, original, sha


class BuyAtNamedSettlement(original.PlannerPolicy):
    def __init__(self):
        super().__init__(waiting_cost=True)

    def _price_settlement(self, view, site, prior_target):
        move = super()._price_settlement(view, site, prior_target)
        record = self.waiting_cost_decision
        if record is None or record["version"] != view.context.version:
            return move
        choice = next(a for a in view.legal_actions if a.kind == "BUY_DEVELOPMENT_CARD")
        record["selected"] = {"kind": choice.kind, "target": choice.target}
        self._priced_purchase = view, choice
        return choice


def example(rows):
    for r in rows:
        d = r["decisions"]["continuation"]
        if (
            d
            and d.get("continuation_price", {}).get("evaluated")
            and all(r[name]["trace"] == r["stock"]["trace"] for name in study.ARMS)
        ):
            break
    else:
        return {"board": None}
    keys = "board", "field", "seat", "layout", "chance"
    slot = {k: r[k] for k in keys}
    stock, stock_events, _ = original.play(slot)
    game, events, forced = original.play(slot, BuyAtNamedSettlement())
    assert encode(stock) == encode(r["stock"])
    assert all(
        encode(d[k]) == encode(forced[k]) for k in ("version", "turn", "stock", "hand", "price")
    )
    study.base.old.validate_intervention(stock_events, events, forced)
    assert stock["deck"] == game["deck"]
    assert all(a == b for a, b in zip(stock["rolls"], game["rolls"]))
    return {
        **slot,
        "root_turn": d["turn"],
        "root_version": d["version"],
        "target": d["stock"]["target"],
        "native": {
            arm: {
                "winner": g["winner"],
                "points": g["points"],
                "finish": g["turn"],
                "trace": g["trace"],
                **study.previous.race(g, e, slot, d),
            }
            for arm, g, e in (("stock", stock, stock_events), ("forced_card", game, events))
        },
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("write", "verify"))
    args = cli.parse_args()
    rows = list(
        map(json.loads, gzip.decompress((HERE / "games.jsonl.gz").read_bytes()).splitlines())
    )
    result = example(rows)
    path = HERE / "agreement-fork.json"
    if args.mode == "write":
        dump(path, result)
    else:
        assert result == json.loads(path.read_bytes())
    print("Exploratory complete-game fork", result["board"], sha(encode(result)))
