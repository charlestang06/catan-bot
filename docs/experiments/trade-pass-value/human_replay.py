"""Describe how the frozen pass rule changes v6 offers at recorded human decisions."""

from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "model"))
from pass_model import explain
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.learned_trade import LearnedTradePlanner
from colonist_rl.trades import validate_trade_offer


def read_rows(path):
    with gzip.open(path, "rt") as stream:
        return {r["id"]: r for r in map(json.loads, stream)}


def score():
    data = HERE.parents[2] / "datasets/stac-decisions-v1/holdout"
    inputs = read_rows(data / "decisions.jsonl.gz")
    targets = read_rows(data / "labels.jsonl.gz")
    assert inputs.keys() == targets.keys()
    batches = defaultdict(list)
    for row in inputs.values():
        batches[row["game_id"], row["sql_action"]].append(row)
    policies = {}
    counts = defaultdict(Counter)
    predictions = []
    for (game, index), batch in sorted(batches.items()):
        (ordinary,) = [r for r in batch if r["kind"] == "ordinary"]
        view = view_from_dict(ordinary["observation"])
        key = game, view.player_id
        if key not in policies:
            policies[key] = (PlannerPolicy(), LearnedTradePlanner())
        native, learned = policies[key]
        direct = [r for r in batch if r["kind"] == "proposal"]
        if ordinary["deployment_window"] or direct:
            original = native.propose(view)
            offer = learned.propose(view)
            assert original is None or original == offer
            assert offer is None or validate_trade_offer(offer, view, view.context)
            extra = offer is not None and original is None
            assessment = explain(view, offer) if extra else None
            veto = bool(assessment and assessment["pass"])
            seen = {
                "game": game,
                "sql_action": index,
                "first_window": ordinary["deployment_window"],
                "native": bool(original),
                "extra": extra,
                "veto": veto,
            }
            if ordinary["deployment_window"]:
                c = counts["first_windows"]
                c["windows"] += 1
                c["native_sends"] += original is not None
                c["learned_sends"] += offer is not None
                c["gated_sends"] += offer is not None and not veto
                c["vetoes"] += veto
            for r in direct:
                assert r["observation"] == ordinary["observation"]
                human = targets[r["id"]]["human_offer"]
                same_terms = (
                    offer is not None
                    and offer.give == tuple(human["give"])
                    and offer.receive == tuple(human["receive"])
                )
                exact = same_terms and offer.recipient == human["recipient"]
                for subset in ["all_direct"] + (
                    ["first_window_direct"] if r["deployment_window"] else []
                ):
                    c = counts[subset]
                    c["human_proposals"] += 1
                    c["learned_sends"] += offer is not None
                    c["gated_sends"] += offer is not None and not veto
                    c["vetoes"] += veto
                    c["learned_exact"] += exact
                    c["gated_exact"] += exact and not veto
                    c["learned_terms"] += same_terms
                    c["gated_terms"] += same_terms and not veto
                seen["observed_offer"] = human
                seen["exact"] = exact
            if veto:
                seen["vetoed_offer"] = [offer.recipient, offer.give, offer.receive]
                seen["estimated_send_deltas"] = [
                    assessment["focal_send_minus_pass"],
                    assessment["recipient_send_minus_pass"],
                ]
            predictions.append(seen)
        label = targets[ordinary["id"]]
        if label["human_action"] or label["human_action_kind"] == "COMPOUND_MARITIME_TRADE":
            assert learned.act(view) == native.act(view)
    assert (
        counts["first_windows"]["windows"] == 436 and counts["all_direct"]["human_proposals"] == 18
    )
    summary = dict(games=len({r["game"] for r in predictions}), counts=counts)
    (HERE / "human-replay.json").write_text(json.dumps(summary, indent=2) + "\n")
    raw = b"".join(json.dumps(r, separators=(",", ":")).encode() + b"\n" for r in predictions)
    (HERE / "human-replay-predictions.jsonl.gz").write_bytes(gzip.compress(raw, mtime=0))
    print(summary)


if __name__ == "__main__":
    score()
