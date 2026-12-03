"""Fit the eight-coefficient conditional choice model on the frozen development games."""
from dataclasses import dataclass
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer
from learned_trade import FEATURES, HERE, design, offer_key

DATA = HERE.parents[2]/"datasets/stac-decisions-v1"
DEV_GAMES = tuple(f"s2-league5-game{i}" for i in range(1,6))
PRECISION = 2.0


@dataclass
class Example:
    decision_id: str
    game: str
    window: bool
    view: object
    offers: list
    features: np.ndarray
    target: int | None
    human_offer: TradeOffer


def read_proposals(path):
    meta = json.loads((path/"manifest.json").read_text())
    if meta["split"] not in ("development","holdout"):
        raise ValueError("expected named frozen corpus split")
    def records(filename):
        blob = (path/filename).read_bytes()
        if hashlib.sha256(blob).hexdigest() != meta["file_sha256"][filename]:
            raise ValueError("trace file failed digest check")
        rows = (json.loads(line) for line in gzip.decompress(blob).splitlines())
        return {r["id"]:r for r in rows if r["kind"] == "proposal"}
    states, labels = records("decisions.jsonl.gz"), records("labels.jsonl.gz")
    if states.keys() != labels.keys():
        raise ValueError("proposal observations and labels do not align")
    examples = []
    for key,v in sorted(states.items()):
        view = view_from_dict(v["observation"])
        human = TradeOffer(**labels[key]["human_offer"])
        if human.proposer != view.player_id:
            raise ValueError("source offer direction disagrees with observation")
        offers,x = design(view)
        keys = [offer_key(o) for o in offers]
        found = keys.index(offer_key(human)) if offer_key(human) in keys else None
        examples.append(Example(key,v["game_id"],v["deployment_window"],view,offers,x,found,human))
    return examples


def objective(w, rows):
    loss = PRECISION*float(w@w)/2
    grad = PRECISION*w.copy()
    hessian = PRECISION*np.eye(len(w))
    for ex in rows:
        x = ex.features
        scores = x@w
        high = scores.max()
        mass = np.exp(scores-high)
        p = mass/mass.sum()
        avg = p@x
        centered = x-avg
        loss += high + np.log(mass.sum()) - scores[ex.target]
        grad += avg-x[ex.target]
        hessian += (centered.T*p)@centered
    return loss,grad,hessian


def fit(examples):
    if {e.game for e in examples} - set(DEV_GAMES):
        raise ValueError("only frozen development game IDs may enter fitting")
    rows = [e for e in examples if e.target is not None]
    if not rows:
        raise ValueError("no development label inside the choice set")
    w = np.zeros(len(FEATURES))
    for _ in range(50):
        before,g,hessian = objective(w,rows)
        if np.linalg.norm(g,np.inf)<1e-9:
            break
        direction = np.linalg.solve(hessian,g)
        step=1.0
        while step>1e-8 and objective(w-step*direction,rows)[0]>before:
            step *= 0.5
        w -= step*direction
    loss,g,_ = objective(w,rows)
    if np.linalg.norm(g,np.inf)>1e-6:
        raise RuntimeError("conditional likelihood fit did not converge")
    return w,loss


def fit_artifact():
    path = DATA/"development"
    source = json.loads((path/"manifest.json").read_text())
    if source["split"]!="development" or {r["game_id"] for r in source["games"]}!=set(DEV_GAMES):
        raise ValueError("development split manifest changed")
    examples = read_proposals(path)
    weights,loss = fit(examples)
    rows = [ex for ex in examples if ex.target is not None]
    size_counts = [sum(sum(e.human_offer.give)==size for e in rows) for size in (1,2)]
    inputs = [[e.decision_id,e.human_offer.proposer,offer_key(e.human_offer),[offer_key(o) for o in e.offers],e.features.round(12).tolist()] for e in examples]
    input_digest = hashlib.sha256(json.dumps(inputs,separators=(",",":")).encode()).hexdigest()
    return {"version":1,"model":"conditional-logit-v1","features":list(FEATURES),
            "weights":weights.round(12).tolist(),"ridge_precision":PRECISION,
            "penalized_train_nll":float(loss), "development_ids":list(DEV_GAMES),
            "development_fit_inputs_sha256":input_digest,
            "implementation_sha256":hashlib.sha256((HERE/"learned_trade.py").read_bytes()).hexdigest(),
            "fit_input_proposals":len(examples),"fit_in_domain_proposals":len(rows),
            "fit_out_of_domain_proposals":len(examples)-len(rows),
            "in_domain_paid_card_counts_by_size":size_counts,
            "in_domain_ids":[e.decision_id for e in rows]}


if __name__=="__main__":
    result = fit_artifact()
    (HERE/"learned-choice.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result["fit_input_proposals"],result["fit_in_domain_proposals"],result["weights"])
