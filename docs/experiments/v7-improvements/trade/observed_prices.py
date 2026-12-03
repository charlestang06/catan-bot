"""Price the 38 verified directed human requests using v7 on their native observations."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.incoming_trade_risk import (
    affordable_build_points,
    hand_after_trade,
    point_build_options,
)
from colonist_rl.planner.goal_trade import _BUILDINGS
from colonist_rl.planner.priced_trade import propose_protected_priced_trade

HERE = Path(__file__).resolve().parent


def trade_terms(offer):
    if offer is None:
        return None
    return offer["proposer"], offer["recipient"], tuple(offer["give"]), tuple(offer["receive"])


def score(folder):
    manifest = json.loads((folder / "manifest.json").read_bytes())
    for name, digest in manifest["file_sha256"].items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
    by_window = {"first": Counter(), "later": Counter()}
    examples = []
    ordinary, replies, proposed = {}, {}, {}
    with (
        gzip.open(folder / "decisions.jsonl.gz", "rt") as decisions,
        gzip.open(folder / "labels.jsonl.gz", "rt") as labels,
    ):
        for r, label in zip(map(json.loads, decisions), map(json.loads, labels), strict=True):
            assert r["id"] == label["id"]
            game = r["game_id"]
            sql = r["sql_action"]
            context = r["observation"]["observation"]["context"]
            if r["kind"] == "ordinary":
                assert (game, sql) not in ordinary
                ordinary[game, sql] = (
                    context["turn_number"],
                    label["human_action_kind"],
                    trade_terms(label["next_offer"]),
                )
            if r["kind"] == "response":
                reply = (sql, context["actor"], label["human_accept"])
                replies.setdefault((game, context["offer"]["offer_id"]), []).append(reply)
            if r["kind"] != "proposal":
                continue
            assert isinstance(r["deployment_window"], bool)
            window = "first" if r["deployment_window"] else "later"
            human = label["human_offer"]
            view = view_from_dict(r["observation"])
            assert view.context.actor == view.context.turn_owner == human["proposer"]
            z = by_window[window]
            z["directed_human_proposals"] += 1
            builds = [
                (cost, points)
                for cost, points in point_build_options(view, view.player_id)
                if cost in _BUILDINGS
            ]
            before = affordable_build_points(view.hand, builds)
            hand = hand_after_trade(view.hand, human["give"], human["receive"])
            assert all(n >= 0 for n in hand)
            after = affordable_build_points(hand, builds)
            assert (game, human["offer_id"]) not in proposed
            proposed[game, human["offer_id"]] = (
                sql,
                view.context.turn_number,
                after > 0,
                trade_terms(human),
            )
            z["could_buy_connected_point_build_before_human_offer"] += before > 0
            z["could_buy_connected_point_build_if_human_offer_accepted"] += after > 0
            z["human_terms_newly_fund_a_connected_point_build"] += after > 0 and before == 0
            z["human_price_in_stock_shape"] += (
                1 <= sum(human["give"]) <= 2
                and sum(human["receive"]) == 1
                and not any(a and b for a, b in zip(human["give"], human["receive"], strict=True))
            )
            offer = propose_protected_priced_trade(view)
            z["would_propose_on_this_observation"] += offer is not None
            if offer is None:
                continue
            terms = list(offer.give) == human["give"] and list(offer.receive) == human["receive"]
            exact = terms and offer.recipient == human["recipient"]
            z["matched_terms"] += terms
            z["matched_recipient_regardless_of_terms"] += offer.recipient == human["recipient"]
            z["matched_terms_and_recipient"] += exact
            if window == "later":
                examples.append(
                    {
                        "game": r["game_id"],
                        "event_index": r["event_index"],
                        "terms_matched": terms,
                        "recipient_matched": offer.recipient == human["recipient"],
                    }
                )
    next_action = {"point_fundable": Counter(), "no_point_fundable": Counter()}
    for (game, offer_id), (sql, turn, fundable, terms) in proposed.items():
        reply = replies.get((game, offer_id), [])
        if reply != [(sql, terms[1], True)] or ordinary.get((game, sql)) != (
            turn,
            "DOMESTIC_TRADE",
            terms,
        ):
            continue
        next_turn, kind, _ = ordinary.get((game, sql + 1), (None, "unobserved", None))
        key = "point_fundable" if fundable else "no_point_fundable"
        next_action[key][kind if next_turn == turn else "no_further_same_turn_snapshot"] += 1
    return {
        "source_sha256": manifest["file_sha256"],
        "by_window": by_window,
        "next_native_action_after_exact_linked_acceptances": next_action,
        "later_request_examples_where_v7_proposes": examples,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    result = {p: score(args.dataset / p) for p in ("development", "holdout")}
    assert (
        sum(
            c["directed_human_proposals"]
            for values in result.values()
            for c in values["by_window"].values()
        )
        == 38
    )
    (HERE / "observed-prices.json").write_text(json.dumps(result, indent=2) + "\n")
