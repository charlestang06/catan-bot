"""Replay and instrument a prespecified price disagreement from a completed panel."""

import argparse
import json
import math
import sys
from dataclasses import asdict
from unittest.mock import patch

import numpy as np
from paired import GAMES, HERE, PAIRS

sys.path.insert(0, str(GAMES))
import run

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.contracts import TradeOffer
from colonist_rl.incoming_trade_risk import hand_after_trade
from colonist_rl.planner import learned_trade as pricing
from colonist_rl.planner.priced_trade import protected_priced_trade_decision
from colonist_rl.trades import validate_trade_offer


def normalized(offer):
    return [offer.recipient, list(offer.give), list(offer.receive)]


def explain(view, tracker, raw):
    """Reconstruct the eight STAC price features from the acting player's public view."""
    partner, give, take = raw
    offer = TradeOffer(
        "choice-" + str(view.player_id) + "-" + str(view.context.version),
        view.player_id,
        partner,
        tuple(give),
        tuple(take),
    )
    assert validate_trade_offer(offer, view, view.context) and pricing._recipient_can_trade(
        view, offer
    )
    options = pricing._spend_options(view)
    after = hand_after_trade(view.hand, offer.give, offer.receive)
    before_kinds = pricing._affordable_kinds(view.hand, options)
    new = pricing._affordable_kinds(after, options) - before_kinds
    supply = pricing._production_shares(view)
    size = sum(give)
    normalized_give = np.array(give) / size
    requested = next(i for i, v in enumerate(take) if v)
    player = next(p for p in view.players if p.player_id == partner)
    default_expected = (player.resource_count / 5,) * 5
    beliefs = next((b.expected for b in view.beliefs if b.player_id == partner), default_expected)
    avail = np.clip(beliefs, 0, 1)
    row = [
        size - 1,
        int(bool(new & {"BUILD_SETTLEMENT", "BUILD_CITY"})),
        int(bool(new & {"BUILD_ROAD", "BUY_DEVELOPMENT_CARD"})),
        pricing._progress(after, options) - pricing._progress(view.hand, options),
        float(normalized_give @ supply - supply[requested]),
        float(avail[requested]),
        float(normalized_give @ (1 - avail)),
        player.victory_points / view.rules.victory_points,
    ]
    logit = math.fsum(y * beta for y, beta in zip(row, pricing._WEIGHTS, strict=True))
    result = {
        "price": raw,
        "direct_public_features": row,
        "stac_logit": logit,
        "hand_after": after,
        "newly_affordable": sorted(new),
        "recipient_guard_passed": True,
        "exact_offer_legal": True,
    }
    model = run.candidate_module()
    d = model.target_distance(view, tracker)
    if d is not None:
        menu, logits, eta = model.pricing_menu(view, d)
        i = next(i for i, o in enumerate(menu) if normalized(o) == raw)
        assert math.isclose(logits[i], logit, rel_tol=1e-12, abs_tol=1e-12)
        result.update(
            remaining_edges=d,
            destination_eta=float(eta[i]),
            destination_score=logit - math.log1p(eta[i]),
        )
    return result


def inspect(panel, left, right, unconverted=False):
    metrics = json.loads((HERE / f"{panel}.json").read_bytes())
    counts = metrics["comparisons"][f"{left}_minus_{right}"]["first_offers"]
    if unconverted:
        chosen = counts.get("first_unconverted")
        policy = "first changed offer accepted for the left arm with no paid build that turn"
    else:
        chosen = counts.get("first_accepted") or counts.get("first")
        policy = (
            "first acceptance at first different proposal"
            if counts.get("first_accepted")
            else "first different proposal"
        )
    if chosen is None:
        return {
            "panel": panel,
            "left": left,
            "right": right,
            "selection": policy,
            "matching_case": None,
        }
    board, seat, turn = chosen["board"], chosen["seat"], chosen["turn"]
    slot = next(s for s in run.BOARDS[str(board)]["slots"] if s["seat"] == seat)
    counterparties = {w["sent"][0] for w in chosen["arms"].values() if w["sent"]}
    next_turns = {(turn + (p - seat) % 4, p) for p in counterparties}
    raw_offers = []
    for w in chosen["arms"].values():
        if w["sent"] and w["sent"] not in raw_offers:
            raw_offers.append(w["sent"])
    data = {}
    shared_public = None
    for arm in (left, right):
        expected = chosen["arms"][arm]
        selected = {}
        decisions = []

        def capture(view, focal, w, expected=expected, selected=selected):
            if w["turn"] != turn:
                return
            assert (
                view.player_id == seat
                and w["prefix"] == chosen["history"]
                and w["sent"] == expected["sent"]
            )
            public = observation_to_dict(view)
            protected = protected_priced_trade_decision(view, finisher=focal._finisher)
            assert protected.offer is None and protected.blocked_offer is None
            selected.update(
                public=public,
                target=w["plan_target"],
                route=w["plan_route"],
                price_options=[explain(view, focal.destination_plan, raw) for raw in raw_offers],
            )

        step = run.Chance.step

        def checked_step(this, env, view, action, decisions=decisions, step=step):
            t, p = view.context.turn_number, view.player_id
            if (t, p) == (turn, seat) or (t, p) in next_turns or (t == turn and view.context.offer):
                assert action in view.legal_actions
                decisions.append(
                    {
                        "turn": t,
                        "seat": p,
                        "choice": asdict(action),
                        "free_roads": view.context.free_roads,
                    }
                )
            return step(this, env, view, action)

        with patch.object(run.Chance, "step", new=checked_step):
            replay = run.simulate(board, slot, arm, observe_window=capture)
        assert replay["trace"] == expected["trace"] and replay["winner"] == expected["winner"]
        actual = next(w for w in replay["windows"] if w["turn"] == turn)
        for k in (
            "sent",
            "accepted",
            "first_paid",
            "first_paid_target",
            "plan_target",
            "plan_route",
        ):
            assert actual.get(k) == expected.get(k)
        if shared_public is None:
            shared_public = selected
        else:
            assert selected == shared_public
        data[arm] = {"context": expected, "actor_and_recipient_turn_actions": decisions}
    if left == "candidate" and right == "learned":
        prices = shared_public["price_options"]
        assert len(prices) == 2 and prices[0]["stac_logit"] <= prices[1]["stac_logit"] + 1e-10
        assert prices[0]["destination_score"] >= prices[1]["destination_score"] - 1e-10
    return {
        "panel": panel,
        "left": left,
        "right": right,
        "selection": policy,
        "board": board,
        "seat": seat,
        "turn": turn,
        "prefix": chosen["history"],
        "shared_public_state": shared_public,
        "arms": data,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("panel", choices=["smoke", "development", "pilot", "confirmation"])
    ap.add_argument("comparison", choices=[f"{a}_minus_{b}" for a, b in PAIRS])
    ap.add_argument("--unconverted", action="store_true")
    args = ap.parse_args()
    result = inspect(args.panel, *args.comparison.split("_minus_"), unconverted=args.unconverted)
    label = "unconverted" if args.unconverted else "decision"
    out = HERE / f"{args.panel}-{args.comparison}-{label}.json"
    out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(out.name, result.get("board"), result.get("turn"))
