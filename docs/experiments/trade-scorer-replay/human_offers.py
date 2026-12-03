"""Evaluate three autonomous proposers on the frozen seven-game human panel."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import copy
from dataclasses import asdict
import gzip
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter_ns

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DATA = ROOT/"datasets/stac-decisions-v1"
sys.path.insert(0, str(HERE.parent/"second-tournament-replay"))
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.trades import validate_trade_offer
from learned_trade import make_policy
from road_trade import RoadTradePolicy
from trade_eval import _uniform_domain

MODELS = {"baseline": PlannerPolicy, "road": RoadTradePolicy, "learned": make_policy}
EXPECTED = {
    "road_trade.py": "1c4724504b2cc83f0dbd0b918949efa897cea4618bebc722902331fbb35b83ae",
    "learned_trade.py": "c2b3fb221ca8b4b3b3231002b66e23232b76d2e3431f563a3c2b1b7c980e58d0",
    "learned-choice.json": "a6a062015d846a0984eaa7b061167a48e22c7ad2ea474dbe253cec7cf8637e9c",
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_rows(path):
    with gzip.open(path, "rt") as f:
        return [json.loads(line) for line in f]


def semantic(offer):
    return (offer["recipient"], tuple(offer["give"]), tuple(offer["receive"])) if offer else None


def human_matches(offer, label):
    if label is None:
        return {"dispatched": int(offer is not None)}
    target = semantic(label)
    choice = semantic(offer)
    return {"dispatched": int(offer is not None), "terms": int(bool(choice and choice[1:] == target[1:])),
            "partner": int(bool(choice and choice[0] == target[0])), "exact": int(choice == target)}


def score_rows(inputs, targets):
    observed = {r["id"]: r for r in targets}
    by_game = defaultdict(lambda: defaultdict(list))
    for row in inputs:
        by_game[row["game_id"]][row["sql_action"]].append(row)
    scored = []
    timing = defaultdict(list)
    for game, stream in by_game.items():
        policies = {name: [factory() for _ in range(4)] for name, factory in MODELS.items()}
        for sql_action, batch in sorted(stream.items()):
            owner_row, = [r for r in batch if r["kind"] == "ordinary"]
            v = view_from_dict(owner_row["observation"])
            label = observed[owner_row["id"]]
            offered = {}
            if label["next_completed_domestic"] is not None:
                for name, seats in policies.items():
                    t0 = perf_counter_ns()
                    guess = seats[v.player_id].propose(v)
                    timing[name].append((perf_counter_ns() - t0) / 1e6)
                    if guess is not None and not validate_trade_offer(guess, v, v.context):
                        raise ValueError(f"illegal proposal {game}/{sql_action}/{name}")
                    offered[name] = asdict(guess) if guess is not None else None
                if semantic(offered["baseline"]) != semantic(label["reference_offer"]):
                    raise ValueError("warmed replay recommendation differs from historical validator")
                if offered["baseline"] and not all(semantic(x)==semantic(offered["baseline"]) for x in offered.values()):
                    raise ValueError("candidate changed a funded incumbent proposal")
            for row in batch:
                target = observed[row["id"]]
                result = {k: row[k] for k in ("id", "kind", "game_id", "sql_action", "deployment_window")}
                result["actor"] = row["observation"]["observation"]["player_id"]
                if row["kind"] == "response":
                    w = view_from_dict(row["observation"])
                    result["human_accept"] = target["human_accept"]
                    replies = {}
                    for name, seats in policies.items():
                        a = copy.deepcopy(seats[w.player_id]).act(w)
                        if a not in w.legal_actions or a.kind not in {"ACCEPT_TRADE","REJECT_TRADE"}:
                            raise ValueError("illegal trade response")
                        replies[name] = (a.kind == "ACCEPT_TRADE")
                    result["replies"] = replies
                    result["card_count_accept"] = sum(w.context.offer.give) >= sum(w.context.offer.receive)
                else:
                    if row["kind"] == "proposal":
                        if row["observation"] != owner_row["observation"]:
                            raise ValueError("wire proposal view differs from native pre-action")
                        human = target["human_offer"]
                    elif target["next_completed_domestic"] is not None:
                        human = target["next_offer"]
                    else:
                        continue
                    if set(offered) != set(MODELS):
                        raise ValueError("missing ordinary proposal opportunity")
                    result["human_offer"] = human
                    result["predictions"] = offered
                    result["metrics"] = {name: human_matches(guess, human) for name, guess in offered.items()}
                    if human:
                        offers, partners = _uniform_domain(v)
                        possible = ((tuple(human["give"]), tuple(human["receive"])) in offers and human["recipient"] in partners)
                        result["uniform_expected_exact"] = (1 / (len(offers)*len(partners)) if possible else 0.)
                scored.append(result)
            # Advance the policies on the chronological ordinary action prefix;
            # recipient probes above operate on independent policy-state copies.
            if label["human_action"] or label["human_action_kind"] == "COMPOUND_MARITIME_TRADE":
                calls = [seats[v.player_id].act(v) for seats in policies.values()]
                if any(a not in v.legal_actions for a in calls) or len(set(calls)) != 1:
                    raise ValueError("ordinary decision or action validity differed between trade arms")
    return scored, timing


def panel(rows, games):
    positive = [r for r in rows if r["human_offer"] is not None]
    result = {"rows": len(rows), "positives": len(positive), "games_with_positives": len({r['game_id'] for r in positive}),
              "uniform_expected_exact_matches": sum(r["uniform_expected_exact"] for r in positive), "models": {}}
    rng = np.random.default_rng(198958033)
    sample = rng.integers(len(games), size=(10000, len(games)))
    for name in MODELS:
        metrics = {k: sum(r["metrics"][name][k] for r in positive) for k in ("exact", "terms", "partner", "dispatched")}
        metrics["all_dispatched"] = sum(r["metrics"][name]["dispatched"] for r in rows)
        metrics["dispatched_before_other_action"] = metrics["all_dispatched"] - metrics["dispatched"]
        metrics["by_game"] = {}
        for game in games:
            group = [r for r in rows if r["game_id"] == game]
            pos = [r for r in group if r["human_offer"] is not None]
            metrics["by_game"][game] = {"rows": len(group), "positives": len(pos), "exact": sum(r["metrics"][name]["exact"] for r in pos),
                "terms": sum(r["metrics"][name]["terms"] for r in pos), "all_dispatched": sum(r["metrics"][name]["dispatched"] for r in group)}
        for m in ("exact", "terms"):
            denom = np.array([metrics["by_game"][g]["positives"] for g in games],dtype=int)
            delta = np.array([sum(r["metrics"][name][m]-r["metrics"]["baseline"][m] for r in positive if r["game_id"]==g)
                              for g in games],dtype=int)
            counts = denom[sample].sum(axis=1)
            diffs = delta[sample].sum(axis=1)
            samples = diffs[counts>0]/counts[counts>0]
            # A point interval when all boards have equal effect carries no evidence of equivalence.
            metrics[m+"_rate_minus_baseline"] = {"difference":float(delta.sum()/denom.sum()) if denom.sum() else None,
                "whole_board_bootstrap_95":list(np.quantile(samples,[.025,.975])) if len(samples) and (denom>0).sum()>1 else None,
                "informative_boards":int(np.count_nonzero(denom)), "discordant_boards":sum(any(
                    r["metrics"][name][m]!=r["metrics"]["baseline"][m] for r in positive if r["game_id"]==g) for g in games)}
        result["models"][name] = metrics
    return result


def evaluate(partition, out):
    for name, expected in EXPECTED.items():
        if digest(HERE/name) != expected:
            raise ValueError(f"model identity differs for {name}")
    manifest = json.loads((DATA/partition/"manifest.json").read_text())
    for file, sha in manifest["file_sha256"].items():
        if digest(DATA/partition/file) != sha:
            raise ValueError("corpus differs from manifest")
    games = [g["game_id"] for g in manifest["games"]]
    inputs = read_rows(DATA/partition/"decisions.jsonl.gz")
    targets = read_rows(DATA/partition/"labels.jsonl.gz")
    rows, timing = score_rows(inputs, targets)
    proposals = [r for r in rows if r["kind"] == "proposal"]
    replies = [r for r in rows if r["kind"] == "response"]
    ordinary = [r for r in rows if r["kind"] == "ordinary"]
    answer = {"split": partition, "replay_games": games, "model_sha256": EXPECTED, "data_sha256": manifest["file_sha256"],
              "offers": panel(proposals, games), "offers_in_deployment_window": panel([r for r in proposals if r["deployment_window"]], games),
              "native_all": panel(ordinary,games), "native_first_window": panel([r for r in ordinary if r["deployment_window"]],games),
              "explicit_replies": {"rows":len(replies), "games_with_replies":len({r['game_id'] for r in replies}),
                        "human_accept":sum(r["human_accept"] for r in replies), "human_reject":sum(not r["human_accept"] for r in replies)},
              "latency_ms_on_all_postroll_snapshots": {name:{"median":float(np.median(xs)),"p95":float(np.quantile(xs,.95))}
                                                      for name,xs in timing.items()}}
    for name in (*MODELS, "card_count", "always_accept", "always_reject"):
        confusion = Counter()
        for row in replies:
            pred = (row["replies"][name] if name in MODELS else row["card_count_accept"] if name=="card_count" else name=="always_accept")
            confusion["T" if pred == row["human_accept"] else "F", "P" if pred else "N"] += 1
        answer["explicit_replies"][name] = {a+b:confusion[a,b] for a in ("T","F") for b in ("P","N")}
    out.mkdir(parents=True,exist_ok=True)
    (out/(partition+"-human-offers.json")).write_text(json.dumps(answer,indent=2)+"\n")
    raw="".join(json.dumps(r,separators=(",",":"),sort_keys=True)+"\n" for r in rows)
    (out/(partition+"-offer-predictions.jsonl.gz")).write_bytes(gzip.compress(raw.encode(),mtime=0))
    for source in ("offers","offers_in_deployment_window","native_first_window"):
        print(source,answer[source]["rows"],answer[source]["positives"],
              {k:(v["exact"],v["terms"],v["all_dispatched"]) for k,v in answer[source]["models"].items()})


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--partition",choices=["development","holdout"],required=True)
    parser.add_argument("--out",type=Path,default=HERE)
    args=parser.parse_args()
    evaluate(args.partition,args.out)
