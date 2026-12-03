"""Check partner predictions only on recorded proposer observations and linked human replies."""
from collections import Counter
from hashlib import sha256
import gzip
import json

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer
from colonist_rl.trades import validate_trade_offer
from human_replay import HERE, records
from partner import policy


def offer_from_terms(actor, terms, oid):
    return TradeOffer(oid,actor,terms[0],tuple(terms[1]),tuple(terms[2]))


def eligible_price(offer):
    return sum(offer.give) in (1,2) and sum(offer.receive)==1


def run():
    inputs, labels = records("decisions.jsonl.gz"), records("labels.jsonl.gz")
    with gzip.open(HERE/"human-predictions.jsonl.gz","rt") as f:
        previous={(r["game"],r["sql_action"]):r for r in map(json.loads,f)}
    # The response observation identifies the offer and carries the legal response
    # menu. No recipient observation or hand enters the fitted prediction.
    linked={}
    for r in inputs.values():
        if r["kind"]=="response":
            response=view_from_dict(r["observation"])
            off=response.context.offer
            key=r["game_id"],off.offer_id,off.proposer,off.recipient,off.give,off.receive
            assert key not in linked
            linked[key]=labels[r["id"]]["human_accept"]
    counts=Counter()
    checked=[]
    coef=policy.model()
    for r in inputs.values():
        if r["kind"] not in ("ordinary","proposal"):
            continue
        base=previous.get((r["game_id"],r["sql_action"]))
        if base is None:
            continue
        view=view_from_dict(r["observation"])
        old=base["proposals"]["learned"]
        new=old
        if old is not None and base["proposals"]["default"] is None:
            offer=offer_from_terms(view.player_id,old,f"choice-{view.player_id}-{view.context.version}")
            choices=policy.candidates(view,offer)
            prob=policy.probabilities([policy.features(view,c) for c in choices],coef)
            new=[choices[policy.select(choices.index(offer),prob)].recipient,*old[1:]]
        if r["kind"]=="ordinary":
            if base["first_window"]:
                counts["first_windows"]+=1
                counts["changed_recipients"]+=old!=new
            continue
        human=labels[r["id"]]["human_offer"]
        human_terms=[human["recipient"],human["give"],human["receive"]]
        counts["recorded_human_offers"]+=1
        counts["partner_model_exact"]+=new==human_terms
        counts["learned_exact"]+=old==human_terms
        counts["price_matches"]+=old is not None and old[1:]==human_terms[1:]
        off=offer_from_terms(human["proposer"],human_terms,human["offer_id"])
        key=r["game_id"],off.offer_id,off.proposer,off.recipient,off.give,off.receive
        assert view.player_id==off.proposer and validate_trade_offer(off,view,view.context)
        if key not in linked or not eligible_price(off):
            continue
        x=policy.features(view,off)
        checked.append(dict(row=r["id"], terms=[off.recipient,off.give,off.receive], accepted=linked[key],
                            predicted=float(policy.probabilities([x],coef)[0]), clipped_expected_card=x[0],
                            compatible_nonworsening_and_paying=x[2]))
    assert counts["recorded_human_offers"]==18 and counts["first_windows"]==436
    result=dict(games=7,behavior=dict(counts), linked_human_eligible_prices=len(checked),
                accepted=sum(q["accepted"] for q in checked), observed=checked,
                weights_sha256=sha256((HERE/"partner/coefficients.json").read_bytes()).hexdigest())
    if checked:
        y=np.array([q["accepted"] for q in checked],dtype=float)
        stats={}
        for k in ("predicted","clipped_expected_card","compatible_nonworsening_and_paying"):
            v=np.array([q[k] for q in checked])
            stats[k]=dict(mean=float(v.mean()),brier=float(np.mean((v-y)**2)))
        result["diagnostic"]=stats
    (HERE/"human-partner.json").write_text(json.dumps(result,indent=2)+"\n")
    print({k:v for k,v in result.items() if k!="observed"})


if __name__=="__main__":
    run()
