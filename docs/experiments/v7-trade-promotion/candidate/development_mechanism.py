"""Compare predicted funding time with real purchases of the same pre-trade destination."""

from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import mean

from verify import candidate, run, scalar_wait
from colonist_rl.planner.road_plan_value import HORIZON


HERE = Path(__file__).resolve().parent


class ReachedRoot(Exception):
    """The full public prefix through the selected first difference has been replayed."""


def first_disagreement(row):
    learned, challenger = (row["arms"][name] for name in ("learned", "candidate"))
    for left, right in zip(learned["windows"], challenger["windows"]):
        assert left["prefix"] == right["prefix"]
        if left["sent"] != right["sent"]:
            assert left["fallback"] and right["fallback"]
            assert left["plan_target"] is not None and left["plan_target"] == right["plan_target"]
            return left, right
    assert learned["trace"] == challenger["trace"]


def sample(row, windows):
    left, right = windows
    board, seat, turn = row["board"], row["seat"], left["turn"]
    slot = next(s for s in run.BOARDS[str(board)]["slots"] if s["seat"] == seat)
    result = {"board": board, "seat": seat, "turn": turn, "target": left["plan_target"],
              "prefix": left["prefix"]}
    def inspect(view, focal, window):
        if window["turn"] != turn:
            return
        assert window["prefix"] == left["prefix"] and window["sent"] == left["sent"]
        distance = candidate.target_distance(view, focal.destination_plan)
        assert distance in (0, 1)
        result["roads_to_pay"] = distance
        offers, logits, etas = candidate.pricing_menu(view, distance)
        by_terms = {json.dumps(run.terms(o)): i for i,o in enumerate(offers)}
        for name, w in (("learned",left),("candidate",right)):
            idx = by_terms[json.dumps(w["sent"])]
            assert scalar_wait(view, offers[idx], distance) == etas[idx]
            record = row["arms"][name]
            arrival = next((t for t,k,v in record["paid_builds"]
                            if t >= turn and k == "BUILD_SETTLEMENT" and v == result["target"]), None)
            assert arrival is None or (arrival-turn) % 4 == 0
            observed_wait = (arrival-turn)//4 if arrival is not None else None
            result[name] = {
                "offer":w["sent"], "base_logit":float(logits[idx]), "eta_if_accepted":etas[idx],
                "accepted":w["accepted"], "first_paid":w.get("first_paid"),
                "arrival_turn":arrival, "own_turns_to_target":observed_wait,
                "capped_own_turns":min(HORIZON, observed_wait) if arrival is not None else HORIZON,
                "winner":record["winner"],
            }
        assert result["candidate"]["eta_if_accepted"] < result["learned"]["eta_if_accepted"]
        raise ReachedRoot

    try:
        run.simulate(board,slot,"learned",observe_window=inspect)
    except ReachedRoot:
        return result
    raise AssertionError("Did not revisit the learned price prefix")


def summarize(examples):
    if not examples:
        return {"positions": 0}
    stats = {"positions": len(examples), "boards": len({r["board"] for r in examples})}
    for arm in ("learned","candidate"):
        records = [r[arm] for r in examples]
        stats[arm] = {
            "accepted":sum(r["accepted"] for r in records),
            "buys_same_turn":dict(Counter(r["first_paid"] or "none" for r in records)),
            "arrived_in_game":sum(r["arrival_turn"] is not None for r in records),
            "arrived_before_horizon":sum(r["capped_own_turns"] < HORIZON for r in records),
            "mean_estimated_if_accepted":mean(r["eta_if_accepted"] for r in records),
            "mean_observed_capped":mean(r["capped_own_turns"] for r in records),
        }
    return stats


if __name__ == "__main__":
    with gzip.open(run.HERE/"development/cases.jsonl.gz","rt") as f:
        cases = list(map(json.loads,f))
    assert len(cases)==64 and all(199201000 <= r["board"] <= 199201015 for r in cases)
    examples = []
    for row in cases:
        diff = first_disagreement(row)
        if diff:
            examples.append(sample(row,diff))
    both = [r for r in examples if r["learned"]["accepted"] and r["candidate"]["accepted"]]
    result = {"assignments":len(cases), "horizon":HORIZON, "all_changes":summarize(examples),
              "both_accepted":summarize(both), "positions":examples}
    (HERE/"development-mechanism.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print({k:v for k,v in result.items() if k!="positions"})
