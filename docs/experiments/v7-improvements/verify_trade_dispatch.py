"""Replay the production proposal dispatcher against the independent v7 game journal."""

import gzip
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.trade_timing import TradeRevisit
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker
from tools.joint_strategy_match import ChanceTape, new_match
from tools.turn_win_study import _action

HERE = Path(__file__).resolve().parent
TIMINGS = {
    "base": "single",
    "after_abstention": "after-abstention",
    "after_refusal": "after-refusal",
    "full_second": "second-window",
}


def record(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode() + b"\n"


class ObservedPlanner(PlannerPolicy):
    def __init__(self, *, v8):
        super().__init__(road_building_finish=v8)
        self.calls = 0
        self.occasion = 0
        self.turn = None
        self.offer = None

    def propose(self, view):
        turn = view.context.turn_number
        self.occasion = self.occasion + 1 if turn == self.turn else 1
        self.turn = turn
        self.calls += 1
        self.offer = super().propose(view)
        return self.offer


def play(board, seat, field, timing, *, v8=False, domain=941360):
    table = {"mixed": "mixed", "peer": "heuristics"}.get(field, "hybrid")
    driver = new_match(board, seat, table)
    if field == "peer":
        driver.policies = {p: PlannerPolicy(funding=False) for p in driver.policies}
    defer = timing == "defer-until-offer"
    driver.planner_trade_timing = "after-abstention" if defer else timing
    policy = ObservedPlanner(v8=v8)
    tape = ChanceTape(_key(board, domain, seat), driver, reuse_observations=True)
    deck = hashlib.sha256(record(driver.env.game.state.development_listdeck)).hexdigest()
    late_offers = {}
    trace = hashlib.sha256()
    while True:
        before = driver.view.context.version
        previous_calls = policy.calls
        driver.maybe_offer(focal_policy=policy)
        view = driver.view
        if defer and policy.calls != previous_calls:
            if policy.offer is None:
                driver._trade_revisit = TradeRevisit("after-abstention", policy.turn, seat, None)
            elif policy.occasion > 2:
                late_offers[policy.turn] = {
                    "offer": asdict(policy.offer),
                    "lookup": policy.occasion,
                    "accepted": None,
                    "purchase": None,
                }
        if view.context.version != before:
            trace.update(record(["offer", asdict(view.context.offer)]))
        selected = policy.act(view) if view.player_id == seat else driver.opponent_action()
        if field == "premium" and view.player_id != seat and selected.kind == "ACCEPT_TRADE":
            offer = view.context.offer
            proposer = next(p for p in view.players if p.player_id == offer.proposer)
            if (
                proposer.victory_points >= 7
                and proposer.victory_points == max(p.victory_points for p in view.players)
                and sum(offer.give) <= sum(offer.receive)
            ):
                selected = next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
        action = _action(view, selected)
        late = late_offers.get(view.context.turn_number)
        if late is not None:
            if action.offer_id == late["offer"]["offer_id"]:
                late["accepted"] = action.kind == "ACCEPT_TRADE"
            if (
                late["accepted"]
                and late["purchase"] is None
                and view.player_id == seat
                and action.kind in ("BUILD_CITY", "BUILD_SETTLEMENT")
            ):
                late["purchase"] = [action.kind, action.target]
        trace.update(record([view.context.version, view.player_id, asdict(action)]))
        result = tape.step(driver, view, action)
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated and result.winner is not None
            result = {
                "trace": trace.hexdigest(),
                "winner": result.winner,
                "scores": list(driver.env._actual_vp()),
                "sent": driver.focal_offers,
                "accepted": driver.focal_offers_accepted,
            }
            if v8:
                result.update(deck=deck, rolls=tape.rolls, late_offers=late_offers)
            return result


def main():
    _configure_worker()
    source = HERE / "trade/games.jsonl.gz"
    if source.is_file():
        with gzip.open(source, "rt") as file:
            rows = [json.loads(next(file)) for _ in range(16)]
    else:
        rows = [
            json.loads(gzip.decompress((HERE / f"trade/.progress/{board}.json.gz").read_bytes()))
            for board in range(941360000, 941360016)
        ]
    verified = []
    for row in rows:
        for arm, timing in TIMINGS.items():
            actual = play(row["board"], row["seat"], row["field"], timing)
            game = row["arms"][arm]
            expected = {k: game[k] for k in ("trace", "winner", "scores")}
            expected["sent"] = len(game["offers"])
            expected["accepted"] = sum(o["accepted"] for o in game["offers"])
            assert actual == expected, (row["board"], arm, actual, expected)
            verified.append(
                {
                    "board": row["board"],
                    "seat": row["seat"],
                    "field": row["field"],
                    "timing": timing,
                    **actual,
                }
            )
    (HERE / "verified-trade-dispatch.json").write_text(json.dumps(verified, indent=2) + "\n")
    print(f"Verified the full action and offer traces of {len(verified)} games.")


if __name__ == "__main__":
    main()
