"""Audit the guard, base logits and first actual change on excluded or development boards."""

from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "games"))
import run
from colonist_rl.adapters.observation_io import observation_to_dict, view_from_dict
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import RESOURCES
from colonist_rl.incoming_trade_risk import hand_after_trade
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner import learned_trade
from colonist_rl.planner.road_plan_value import HORIZON, ROLLS
from colonist_rl.trades import validate_trade_offer

candidate = run.candidate_module()


def scalar_wait(view, offer, distance):
    """Independently enumerate each synthetic own-turn before bulk maritime payment."""
    after = hand_after_trade(view.hand, offer.give, offer.receive)
    costs = PUBLIC_BUILD_COSTS
    settlement, road, dev = (costs[k] for k in ("BUILD_SETTLEMENT", "BUILD_ROAD", "BUY_DEVELOPMENT_CARD"))
    route = tuple(s + distance * r for s, r in zip(settlement, road, strict=True))
    own = {b.vertex: b.level for b in view.buildings if b.owner == view.player_id}
    income = [[0] * 5 for _ in range(13)]
    for tile in view.board.tiles:
        if tile.number:
            income[tile.number][RESOURCES.index(tile.resource)] += sum(own.get(v, 0) for v in view.board.tile_vertices[tile.id])
    ratios = [4] * 5
    for port in view.board.ports:
        if set(port.vertices).intersection(own):
            for i, resource in enumerate(RESOURCES):
                if port.resource in (None, resource):
                    ratios[i] = min(ratios[i], port.ratio)

    def route_payable(hand):
        missing = sum(max(0, c-n) for n,c in zip(hand, route, strict=True))
        credit = sum(max(0, n-c)//ratio for n,c,ratio in zip(hand, route, ratios, strict=True))
        return credit >= missing

    if route_payable(after):
        return 0.
    direct = lambda a,c: all(n>=v for n,v in zip(a,c,strict=True))
    options = learned_trade._spend_options(view)
    if not (distance == 1 and direct(after,road)):
        if "BUY_DEVELOPMENT_CARD" in options and direct(after,dev) and not direct(view.hand,dev):
            after = tuple(n-c for n,c in zip(after,dev,strict=True))
        elif "BUILD_ROAD" in options and distance == 0 and direct(after,road) and not direct(view.hand,road):
            after = tuple(n-c for n,c in zip(after,road,strict=True))
    waits = []
    for tape in ROLLS:
        holdings = list(after)
        for turn in range(1,HORIZON):
            for roll in tape[4*turn-4:4*turn]:
                holdings = [n+v for n,v in zip(holdings, income[roll], strict=True)]
            if route_payable(holdings):
                waits.append(turn)
                break
        else:
            waits.append(HORIZON)
    return sum(waits)/len(waits)


def guard_checks():
    outputs = {}
    for case in ("winning", "nonwinning"):
        raw = (run.EXPERIMENTS / "finish-protected-pricing" / f"{case}-root.json").read_bytes()
        view = view_from_dict(json.loads(raw))
        actor, default = candidate.CandidatePlanner(), PlannerPolicy()
        selected = actor.propose(view)
        assert selected == default.propose(view)
        assert (selected is None) == (case == "winning")
        assert actor.act(view) == default.act(view)
        outputs[case] = run.terms(selected)
    return outputs


def first_change():
    checked = dict(windows=0, fallback=0, protected=0, no_offer=0, target_menus=0, repriced_safe_offers=0)
    boards = list(run.assigned(["smoke"])) + list(run.assigned(["development"]))
    for board, slot in boards:
        found = []
        def inspect(view, focal, window):
            if found:
                return
            checked["windows"] += 1
            preserved = learned_trade.LearnedTradePlanner.propose(focal,view)
            assert run.terms(preserved) == window["sent"]
            # Apply the candidate's unbound propose to a warm instance of its subclass;
            # the native learned arm has the identical memory layout and ordinary methods.
            proxy = candidate.CandidatePlanner.__new__(candidate.CandidatePlanner)
            proxy.__dict__.update(focal.__dict__)
            chosen = proxy.propose(view)
            if not window["fallback"]:
                assert chosen == preserved
                checked["protected" if window["protected"] else "no_offer"] += 1
                return
            checked["fallback"] += 1
            d = candidate.target_distance(view, focal.destination_plan)
            if d is None:
                assert chosen == preserved
                return
            offers, logits, etas = candidate.pricing_menu(view,d)
            base = next(offers[i] for i in np.argsort(-logits,kind="stable")
                        if learned_trade._recipient_can_trade(view,offers[i]))
            assert base == preserved
            assert validate_trade_offer(chosen,view,view.context) and learned_trade._recipient_can_trade(view,chosen)
            checked["target_menus"] += 1
            if chosen == preserved:
                return
            options = []
            for offer in (preserved, chosen):
                idx = offers.index(offer)
                expected = scalar_wait(view,offer,d)
                assert expected == etas[idx]
                options.append(dict(offer=run.terms(offer), base_logit=float(logits[idx]), own_turns=expected,
                                    adjusted_logit=float(logits[idx] - np.log1p(expected))))
            checked["repriced_safe_offers"] += 1
            found.append(dict(board=board, seat=slot["seat"], turn=window["turn"],
                              prefix=window["prefix"], destination=focal.destination_plan.target,
                              stored_route=list(focal.destination_plan.route), roads_remaining=d,
                              view=observation_to_dict(view), prices=options))
        original = run.simulate(board,slot,"learned",observe_window=inspect)
        if not found:
            continue
        case = found[0]
        alternative = run.simulate(board,slot,"candidate")
        def outcome(data, expected):
            t = case["turn"]
            w = next(w for w in data["windows"] if w["turn"] == t)
            assert w["prefix"] == case["prefix"] and w["sent"] == expected
            return dict(accepted=w["accepted"], turn_builds=[b for b in data["paid_builds"] if b[0]==t],
                        winner=data["winner"], trace=data["trace"], first_setup_target=data["first_target"],
                        first_setup_target_settled_turn=data["first_target_turn"],
                        priced_target_settled_turn=next(
                            (turn for turn, kind, site in data["paid_builds"]
                             if turn >= t and kind == "BUILD_SETTLEMENT" and site == case["destination"]), None
                        ))
        case["learned"] = outcome(original, case["prices"][0]["offer"])
        case["candidate"] = outcome(alternative, case["prices"][1]["offer"])
        return dict(checked=checked, first_change=case)
    raise AssertionError("No excluded/development reprice")


if __name__ == "__main__":
    result = {"runtime":run.BOOK["native"]["commit"], "policy_sha256":sha256((HERE/"policy.py").read_bytes()).hexdigest(),
              "guard_fixtures":guard_checks(), **first_change()}
    (HERE/"development-check.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(result["checked"], {k:v for k,v in result["first_change"].items() if k!="view"})
