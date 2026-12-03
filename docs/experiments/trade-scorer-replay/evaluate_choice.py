"""Evaluate a frozen conditional choice model with eligible-set and whole-board accounting."""
from __future__ import annotations
from collections import Counter, defaultdict
import argparse
import hashlib
import json
from math import log
from pathlib import Path

import numpy as np

from learned_trade import HERE, HumanChoiceRanker, offer_key
from train_choice import DATA, DEV_GAMES, fit, read_proposals

MODELS = ("conditional_logit","development_size_prior","uniform_legal")


def size_prior(examples):
    counts = Counter(sum(e.human_offer.give) for e in examples if e.target is not None)
    return {n:counts[n]+1 for n in (1,2)}


def ranking(ex, p):
    idx = ex.target
    first = int(np.argmax(p)) if len(p) else None
    result = {"dispatch":bool(len(p)), "exact":bool(first is not None and first==idx),
              "terms":bool(first is not None and ex.offers[first].give==ex.human_offer.give and
                           ex.offers[first].receive==ex.human_offer.receive),
              "partner":bool(first is not None and ex.offers[first].recipient==ex.human_offer.recipient),
              "expected_tied_top1":0.0,"expected_tied_top3":0.0}
    if idx is None:
        return {**result,"nll":None,"mrr":None}
    chosen = p[idx]
    # Features and outputs are bounded. A tight tolerance prevents differences
    # in floating point algebra from breaking mathematical ties in the metrics.
    ties = np.isclose(p,chosen,rtol=1e-12,atol=0)
    above = int(np.count_nonzero((p>chosen)&~ties))
    count = int(np.count_nonzero(ties))
    for k in (1,3):
        result[f"expected_tied_top{k}"] = max(0,min(k-above,count))/count
    return {**result,"nll":-log(chosen),
            "mrr":float(np.mean(1/np.arange(above+1,above+count+1)))}


def predict(ex, weights, prior):
    if ex.offers:
        logits = ex.features@weights
        mass = np.exp(logits-max(logits))
        sizes = [sum(o.give) for o in ex.offers]
        counts = Counter(sizes)
        prior_mass = np.array([prior[size]/counts[size] for size in sizes])
        p = (mass/mass.sum(), prior_mass/prior_mass.sum(), np.full(len(sizes),1/len(sizes)))
    else:
        p=(np.array([]),)*3
    return {"id":ex.decision_id,"game_id":ex.game,"deployment_window":ex.window,
            "legal_candidate_count":len(ex.offers),"human_in_domain":ex.target is not None,
            "models":{k:ranking(ex,prob) for k,prob in zip(MODELS,p,strict=True)}}


def summarize(rows):
    valid = [r for r in rows if r["human_in_domain"]]
    scores = {}
    for model in MODELS:
        def total(key, rr):
            return sum(r["models"][model][key] for r in rr)
        scores[model] = {"top1_exact_count":total("exact",rows),"top1_terms_count":total("terms",rows),
            "top1_partner_count":total("partner",rows),
            "out_of_domain_counted_as_exact_miss":len(rows)-len(valid),
            "tie_adjusted_top1_fraction_all":total("expected_tied_top1",rows)/len(rows) if rows else None,
            "tie_adjusted_top3_fraction_all":total("expected_tied_top3",rows)/len(rows) if rows else None,
            "mean_reciprocal_rank_in_domain":total("mrr",valid)/len(valid) if valid else None,
            "nll_nats_in_domain":total("nll",valid)/len(valid) if valid else None}
    return {"n":len(rows),"games":len({r["game_id"] for r in rows}),
            "in_domain":len(valid),"scores":scores}


def comparisons(rows, layouts):
    out = {}
    for contrast in MODELS[1:]:
        metrics = {}
        for endpoint in ("nll","expected_tied_top1"):
            cl = defaultdict(list)
            for r in rows:
                a,b=(r["models"][model][endpoint] for model in ("conditional_logit",contrast))
                if a is not None and b is not None:
                    cl[layouts[r["game_id"]]].append(a-b)
            ci=None
            estimate=None
            if cl:
                g=np.array([(len(v),sum(v)) for v in cl.values()])
                estimate=float(g[:,1].sum()/g[:,0].sum())
                if len(g)>1:
                    rng=np.random.default_rng(198724929)
                    samples=g[rng.integers(len(g),size=(5000,len(g)))].sum(axis=1)
                    ci=np.quantile(samples[:,1]/samples[:,0],[0.025,0.975]).tolist()
            metrics[endpoint]={"learned_minus_reference":estimate,"whole_board_95pct":ci,
                               "eligible_layouts":len(cl)}
        out[contrast]=metrics
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--split",choices=("development","holdout"),required=True)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    freeze=json.loads((HERE/"choice-protocol.json").read_text())
    for f,digest in (("learned-choice.json",freeze["weights_sha256"]),("learned_trade.py",freeze["model_code_sha256"])):
        if hashlib.sha256((HERE/f).read_bytes()).hexdigest()!=digest:
            raise ValueError(f"{f} differs from frozen scorer")
    source=DATA/args.split
    meta=json.loads((source/"manifest.json").read_text())
    layouts={r["game_id"]:r["board_sha256"] for r in meta["games"]}
    if args.split=="holdout" and set(layouts)&set(DEV_GAMES):
        raise ValueError("source includes a development game")
    dev=read_proposals(DATA/"development")
    evaluation=dev if args.split=="development" else read_proposals(source)
    frozen=HumanChoiceRanker.load()
    rows=[]
    for gid in sorted(layouts):
        if args.split=="development":
            training=[x for x in dev if x.game!=gid]
            weights,_=fit(training)
        else:
            training=dev
            weights=np.array(frozen.weights)
        prior=size_prior(training)
        rows.extend(predict(ex,weights,prior) for ex in evaluation if ex.game==gid)
    result={"split":args.split,"fitting":"leave-one-development-game-out" if args.split=="development" else "frozen-development-only",
            "weights_sha256":freeze["weights_sha256"],"source_decision_sha256":meta["file_sha256"]["decisions.jsonl.gz"],
            "source_label_sha256":meta["file_sha256"]["labels.jsonl.gz"],
            "all_direct":summarize(rows),"first_deployment_window":summarize([r for r in rows if r["deployment_window"]]),
            "paired_whole_layout_differences":comparisons(rows,layouts),"decisions":rows}
    args.out.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps(result["all_direct"]))


if __name__=="__main__":
    main()
