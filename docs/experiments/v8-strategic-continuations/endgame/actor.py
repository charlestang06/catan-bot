"""One public decision intervention per full game, followed by the released planner."""

from collections import Counter
from dataclasses import asdict

from race import Race, late, offer_choices

from colonist_rl.planner import PlannerPolicy


def identity(item):
    if item is None:
        return None
    if hasattr(item, "offer_id") and not hasattr(item, "kind"):
        return {"partner": item.recipient, "give": item.give, "receive": item.receive}
    return {"kind": item.kind, "target": item.target, "partner": item.partner}


class Strategic(PlannerPolicy):
    def __init__(self, mode, *, apply=True):
        super().__init__()
        self.mode = mode
        self.apply = apply
        self.counts = Counter()
        self.decisions = []

    def select(self, v, stock, choices, kind):
        self.counts[kind + "_menus"] += 1
        if self.decisions or not late(v):
            return stock
        self.counts[kind + "_late"] += 1
        model = Race(v)
        if model.worlds is None:
            self.counts[kind + "_infeasible"] += 1
            return stock
        self.counts[kind + "_evaluated"] += 1
        options = []
        for item in choices:
            if kind == "robber":
                scores = model.evaluate(steal=item)
            elif kind == "incoming":
                scores = model.evaluate(
                    offer=v.context.offer if item.kind == "ACCEPT_TRADE" else None
                )
            else:
                scores = model.evaluate(offer=item, outgoing=True)
            cost = 0.035 if kind == "robber" and item.target != stock.target else 0
            options.append((item, scores, scores["value"] - cost))
        old = next(q for q in options if q[0] == stock)
        new = max(options, key=lambda q: q[2])
        if new[2] < old[2] + 0.055:
            return stock
        own = max(options, key=lambda q: q[1]["winner_share"][v.player_id])
        deny = min(
            options, key=lambda q: sum(q[1]["winner_share"]) - q[1]["winner_share"][v.player_id]
        )

        def detail(q):
            return {"decision": identity(q[0]), **q[1]}

        self.decisions.append(
            {
                "origin": kind,
                "version": v.context.version,
                "turn": v.context.turn_number,
                "actor": v.player_id,
                "turn_owner": v.context.turn_owner,
                "focal_total": v.own_victory_points,
                "own_hand": v.hand,
                "players": [asdict(p) for p in v.players],
                "offer": asdict(v.context.offer) if v.context.offer else None,
                "stock": detail(old),
                "selected": detail(new),
                "own_race": detail(own),
                "defensive": detail(deny),
                "menu_count": len(options),
            }
        )
        return new[0] if self.apply else stock

    def act(self, v):
        stock = super().act(v)
        if self.mode == "robber" and stock.kind == "MOVE_ROBBER" and len(v.legal_actions) > 1:
            return self.select(
                v, stock, [a for a in v.legal_actions if a.kind == "MOVE_ROBBER"], "robber"
            )
        if self.mode == "trade" and v.context.offer and len(v.legal_actions) > 1:
            return self.select(v, stock, v.legal_actions, "incoming")
        return stock

    def propose(self, v):
        stock = super().propose(v)
        if self.mode == "trade" and stock is not None:
            return self.select(v, stock, list(offer_choices(v, stock)), "outgoing")
        return stock
