"""Compare V8's two trade policies on decisions made by four humans at the same table.

Run from the repository root with PYTHONPATH=src .venv/bin/python path/to/stac_trades.py.
"""

import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import TradeOffer
from colonist_rl.incoming_trade_risk import protect_against_winning_trade
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.exact_trade import fills_purchase, meets_trade_requirements, spend_options
from colonist_rl.trades import validate_trade_offer

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[3] / "datasets/stac-decisions-v1"


def gate(view, offer):
    assert validate_trade_offer(offer, view, view.context)
    seat = view.player_id
    other = offer.proposer if seat == offer.recipient else offer.recipient
    score = {p.player_id: p.victory_points for p in view.players}
    higher = score[other] > score[seat]
    give, receive = offer.for_player(seat)
    exact = fills_purchase(view.hand, give, receive, spend_options(view).values())
    allowed = meets_trade_requirements(view, offer)
    assert allowed == (exact and not higher)
    if higher:
        return "higher_partner_only" if exact else "both_restrictions"
    return "eligible" if exact else "no_exact_purchase_only"


def partition(name, expected_games):
    data = DATA / name
    games = {game: defaultdict(Counter) for game in sorted(expected_games)}
    examples = []
    decisions = []
    adjacent = {}
    with (
        gzip.open(data / "decisions.jsonl.gz", "rt") as left,
        gzip.open(data / "labels.jsonl.gz", "rt") as right,
    ):
        for dline, yline in zip(left, right, strict=True):
            row, label = json.loads(dline), json.loads(yline)
            assert row["id"] == label["id"]
            if row["kind"] == "ordinary":
                key = row["game_id"], row["sql_action"]
                assert key not in adjacent
                public = row["observation"]["observation"]
                adjacent[key] = (
                    public["player_id"],
                    public["context"]["turn_number"],
                    label["human_action_kind"],
                )
                if label["next_completed_domestic"] is not True:
                    continue
            decisions.append((row, label))

    for row, label in decisions:
        kind = row["kind"]
        view = view_from_dict(row["observation"])
        source = row["game_id"]
        groups = games[source]
        if kind == "response":
            offer = view.context.offer
            assert offer is not None and view.context.actor == offer.recipient
            assert {a.kind for a in view.legal_actions} == {"ACCEPT_TRADE", "REJECT_TRADE"}
            group = groups["human_accepted" if label["human_accept"] else "human_rejected"]
        else:
            offer = TradeOffer(**label["human_offer" if kind == "proposal" else "next_offer"])
            assert offer.proposer == view.player_id
            group = groups["human_proposals" if kind == "proposal" else "completed_by_active_seat"]

        restriction = gate(view, offer)
        group["observations"] += 1
        group[restriction] += 1
        if kind == "ordinary":
            # Score the next verified decision as an outcome, after applying the gate.
            next_move = adjacent.get((source, row["sql_action"] + 1))
            if (
                next_move
                and next_move[:2] == (view.player_id, view.context.turn_number)
                and next_move[2] in PUBLIC_BUILD_COSTS
            ):
                group["next_same_turn_action_was_purchase"] += 1
                if restriction != "eligible":
                    group["blocked_and_next_action_was_purchase"] += 1
                    examples.append(
                        {
                            "id": row["id"],
                            "restriction": restriction,
                            "give": offer.give,
                            "receive": offer.receive,
                            "next_purchase": next_move[2],
                        }
                    )
            continue
        for arm, strict in (("previous", False), ("strict", True)):
            # Policy recommendations are never executed on a recorded human trajectory.
            # Reset to the same snapshot for every prediction; no hypothetical state carries over.
            policy = PlannerPolicy(exact_trades=strict, hidden_vp_timing=False)
            if kind == "response":
                action = protect_against_winning_trade(view, policy.act(view))
                assert action in view.legal_actions
                group[arm + "_accepts"] += action.kind == "ACCEPT_TRADE"
            else:
                proposed = policy.propose(view)
                if proposed is None:
                    continue
                assert validate_trade_offer(proposed, view, view.context)
                group[arm + "_proposed"] += 1
                same_terms = (offer.give, offer.receive) == (proposed.give, proposed.receive)
                group[arm + "_same_terms"] += same_terms
                group[arm + "_same_terms_and_partner"] += (
                    same_terms and offer.recipient == proposed.recipient
                )

    totals = defaultdict(Counter)
    for game in games.values():
        for key, counters in game.items():
            totals[key].update(counters)
    agrees = {}
    accepted, rejected = totals["human_accepted"], totals["human_rejected"]
    for arm in ("previous", "strict"):
        agrees[arm] = (
            accepted[arm + "_accepts"] + rejected["observations"] - rejected[arm + "_accepts"]
        )
    agrees["always_accept"] = accepted["observations"]
    agrees["always_reject"] = rejected["observations"]
    return {
        "boards": len(games),
        "reply_matches": agrees,
        "groups": totals,
        "by_board": games,
        "blocked_completed_deals_preceding_a_purchase": examples,
    }


if __name__ == "__main__":
    split = json.loads((DATA / "split.json").read_text())
    report = {
        "source": "STAC four-player human decision corpus, fixed development and holdout boards.",
        "scope": (
            "Each offer or decision is evaluated only from the acting seat's pre-action view. "
            "The published recipient labels are uniquely linked, voluntary legal responses. "
            "The historical action and any next purchase are outcomes only. "
            "Recorded completed deals, proposals and replies can describe the same exchange. "
            "Agreement is descriptive. A recorded trajectory supplies no result for a new offer."
        ),
        "policies": (
            "V8 exact_trades=False or True, both with the Practice winning-trade guard. "
            "Each recommendation starts from its supplied snapshot. Proposal agreement is "
            "conditional on an observed request, including requests later than a bot's first window."
        ),
        **{part: partition(part, split[part]) for part in ("development", "holdout")},
    }
    (HERE / "stac-results.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
