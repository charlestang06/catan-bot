"""Compare the three fixed v7 proposers on the seven reserved STAC league games."""
from collections import Counter, defaultdict
from dataclasses import asdict
import gzip
import json
from pathlib import Path

from candidate.policy import CandidatePlanner
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.destination_followthrough import DestinationFollowThrough
from colonist_rl.planner.learned_trade import LearnedTradePlanner
from colonist_rl.trades import validate_trade_offer


HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2] / "datasets/stac-decisions-v1/holdout"


def records(name):
    with gzip.open(DATA/name,"rt") as stream:
        return {r["id"]:r for r in map(json.loads, stream)}


def price(offer):
    return [offer.recipient,list(offer.give),list(offer.receive)] if offer else None


def replay():
    features, labels = records("decisions.jsonl.gz"), records("labels.jsonl.gz")
    assert features.keys() == labels.keys()
    opportunities = defaultdict(list)
    for r in features.values():
        opportunities[r["game_id"], r["sql_action"]].append(r)
    totals = Counter()
    decisions, policies = [], {}
    groups = defaultdict(lambda: defaultdict(Counter))
    for (game, idx), rows in sorted(opportunities.items()):
        ordinary, = [r for r in rows if r["kind"] == "ordinary"]
        view = view_from_dict(ordinary["observation"])
        observed = [r for r in rows if r["kind"] == "proposal"]
        assert all(r["observation"] == ordinary["observation"] for r in observed)
        which = (game,view.player_id)
        if which not in policies:
            policies[which] = CandidatePlanner()
        # All price methods use the same warm ordinary policy. No price mutation
        # is dispatched at a human decision, so each method sees identical input.
        policy = policies[which]
        if ordinary["deployment_window"] or observed:
            offers = dict(default=PlannerPolicy.propose(policy,view),
                          learned=LearnedTradePlanner.propose(policy,view),
                          candidate=policy.propose(view))
            assert all(o is None or validate_trade_offer(o,view,view.context) for o in offers.values())
            if offers["default"] is not None:
                assert len(set(offers.values()))==1
            seen = dict(game=game,sql_action=idx,first_window=bool(ordinary["deployment_window"]),
                        plan_target=policy.destination_plan.target,
                        proposals={k:price(o) for k,o in offers.items()})
            if ordinary["deployment_window"]:
                totals["first_windows"]+=1
                totals["first_window_reprices"]+=offers["candidate"]!=offers["learned"]
                for arm,offer in offers.items():
                    groups["first_windows"][arm]["sent"]+=offer is not None
            for r in observed:
                human=labels[r["id"]]["human_offer"]
                seen["human"]=[human["recipient"],human["give"],human["receive"]]
                totals["observed_directed_offers"]+=1
                for arm, offer in offers.items():
                    equal = offer is not None and list(offer.give)==human["give"] and list(offer.receive)==human["receive"]
                    c=groups["observed_directed_offers"][arm]
                    c["sent"]+=offer is not None
                    c["terms"]+=equal
                    c["exact_partner_and_terms"]+=equal and offer.recipient==human["recipient"]
            decisions.append(seen)
        reference=labels[ordinary["id"]]
        if reference["human_action"] or reference["human_action_kind"]=="COMPOUND_MARITIME_TRADE":
            act=policy.act(view)
            actual=reference.get("human_action")
            # A recommendation is only a plan. Discard its remembered destination
            # if the human chose a different road, settlement or other action.
            if json.loads(json.dumps(asdict(act))) != actual and policy.destination_plan.target is not None:
                policy.destination_plan=DestinationFollowThrough()
                policy._last_setup=None
                totals["unexecuted_plan_resets"]+=1
    assert totals["first_windows"] == 436 and totals["observed_directed_offers"] == 18
    raw=b"".join(json.dumps(r,separators=(",",":")).encode()+b"\n" for r in decisions)
    (HERE/"human-predictions.jsonl.gz").write_bytes(gzip.compress(raw,mtime=0))
    result=dict(games=len({g for g,_ in policies}),counts=totals,policies=groups,
                scope="Observed public human states with hypothetical planner destinations cleared after a divergent human action. Human records do not reveal counterfactual acceptance or wins.")
    (HERE/"human-summary.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result)


if __name__=="__main__":
    replay()
