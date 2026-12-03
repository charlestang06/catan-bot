"""Fit a masked ordinary action-kind classifier, then compare fixed policies on the frozen STAC split."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import RESOURCES
from colonist_rl.planner.public_turn_planner import HeuristicViewPolicy

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2] / "datasets/stac-decisions-v1"
KINDS = ("END_TURN", "BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD",
         "MARITIME_TRADE", "PLAY_KNIGHT_CARD", "PLAY_MONOPOLY", "PLAY_ROAD_BUILDING", "PLAY_YEAR_OF_PLENTY")
PAID = frozenset(KINDS[1:5])
FEATURES = ("intercept", *(f"hand_{r}_per_4" for r in RESOURCES), "own_public_vp_fraction",
            "max_rival_public_vp_fraction", "roads_left_fraction", "settlements_left_fraction",
            "cities_left_fraction", "own_dev_count_per_5", *(f"legal_{k}" for k in KINDS[1:]))
SEED = 198956211


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False)+"\n")


def dataset(split):
    folder = DATA / split
    manifest = json.loads((folder / "manifest.json").read_text())
    members = json.loads((DATA / "split.json").read_text())[split]
    assert members == [g["game_id"] for g in manifest["games"]]
    for filename in ("decisions.jsonl.gz", "labels.jsonl.gz"):
        assert sha(folder/filename) == manifest["file_sha256"][filename]

    def read(filename):
        with gzip.open(folder/filename, "rt") as stream:
            return {r["id"]:r for r in map(json.loads, stream)}

    states, labels = read("decisions.jsonl.gz"), read("labels.jsonl.gz")
    assert states.keys() == labels.keys()
    rows = []
    for key, d in states.items():
        lbl = labels[key]
        if d["kind"] != "ordinary" or not lbl.get("human_action"):
            continue
        v = view_from_dict(d["observation"])
        c = v.context
        if c.kind not in ("TURN", "PLAY_TURN") or not c.has_rolled or c.offer is not None:
            continue
        if v.player_id != c.actor or c.actor != c.turn_owner or c.free_roads or c.discard_remaining:
            continue
        options = {a.kind for a in v.legal_actions}
        if "END_TURN" not in options or len(options) < 2:
            continue
        assert options.issubset(KINDS)
        observed = lbl["human_action"]["kind"]
        planner = lbl["planner_action"]["kind"]
        assert observed in options and planner in options and d["game_id"] in members
        rows.append((d, v, observed, planner))
    return members, rows, manifest["file_sha256"]


def encode(view):
    legal = {a.kind for a in view.legal_actions}
    mask = np.array([k in legal for k in KINDS], dtype=bool)
    me = next(p for p in view.players if p.player_id == view.player_id)
    enemy = max(p.victory_points for p in view.players if p.player_id != view.player_id)
    # Inputs are available at the decision; no target action is passed here.
    f = np.array([1., *(n/4 for n in view.hand), me.victory_points/view.rules.victory_points,
                  enemy/view.rules.victory_points, me.roads_left/15, me.settlements_left/5,
                  me.cities_left/4, me.development_count/5, *mask[1:]], dtype=float)
    assert f.shape == (len(FEATURES),)
    return f, mask


def fit(path):
    import torch
    torch.set_num_threads(1)
    games, rows, digest = dataset("development")
    features, masks = zip(*(encode(v) for _,v,_,_ in rows))
    x = torch.from_numpy(np.stack(features))
    mask = torch.from_numpy(np.stack(masks))
    y = torch.tensor([KINDS.index(actual) for _,_,actual,_ in rows])
    w = torch.zeros((len(FEATURES),len(KINDS)), dtype=torch.float64, requires_grad=True)
    optimizer = torch.optim.LBFGS([w], max_iter=300, tolerance_grad=1e-8, tolerance_change=1e-12,
                                  line_search_fn="strong_wolfe")

    def loss():
        optimizer.zero_grad()
        logits = (x @ w).masked_fill(~mask, float("-inf"))
        value = torch.nn.functional.cross_entropy(logits, y, reduction="sum") + w.square().sum()
        value.backward()
        return value

    optimizer.step(loss)
    objective = loss().item()
    output = {"model":"conditional-multinomial-action-kind-v1", "kinds":KINDS, "features":FEATURES,
              "coef_feature_by_kind":w.detach().tolist(), "l2_alpha":2.0,
              "marginal_counts":np.bincount(y.numpy(), minlength=len(KINDS)).tolist(),
              "development_games":games, "development_n":len(rows), "development_sha256":digest,
              "protocol_sha256":sha(HERE/"spending-protocol.json"), "split_sha256":sha(DATA/"split.json"),
              "summed_penalized_objective":objective, "gradient_infinity_norm":w.grad.abs().max().item()}
    write(path, output)


def probabilities(scores, mask):
    out = np.zeros_like(scores, dtype=float)
    out[mask] = np.exp(scores[mask] - np.max(scores[mask]))
    return out / out.sum()


def evaluate(path, split, out):
    model = json.loads(path.read_text())
    assert model["kinds"] == list(KINDS) and model["features"] == list(FEATURES)
    assert model["split_sha256"] == sha(DATA/"split.json")
    assert model["protocol_sha256"] == sha(HERE/"spending-protocol.json")
    games, rows, file_hashes = dataset(split)
    if split=="holdout":
        assert not set(games).intersection(model["development_games"])
    weights = np.array(model["coef_feature_by_kind"])
    prior = np.log(np.array(model["marginal_counts"])+1)
    heuristic = HeuristicViewPolicy(seed=11)
    records = []
    examples = {}
    for d, v, actual, planner in rows:
        f,mask=encode(v)
        rank = probabilities(f @ weights,mask)
        marginal = probabilities(prior,mask)
        choice = KINDS[int(rank.argmax())]
        guesses = (choice, KINDS[int(marginal.argmax())], planner, heuristic.act(v).kind)
        assert all(mask[KINDS.index(k)] for k in guesses)
        yi = KINDS.index(actual)
        records.append((d["game_id"], yi, [KINDS.index(k) for k in guesses],
                        [-np.log(rank[yi]), -np.log(marginal[yi])]))
        outcome = ("model_matched_planner_missed" if choice==actual and planner!=actual else
                   "planner_matched_model_missed" if planner==actual and choice!=actual else None)
        if outcome and outcome not in examples:
            examples[outcome] = {"id":d["id"], "turn":v.context.turn_number, "actor":v.player_id,
                                 "hand":v.hand, "public_vp":[p.victory_points for p in v.players],
                                 "human":actual, "model":choice, "planner":planner, "heuristic":guesses[3],
                                 "probabilities":{k:round(float(p),4) for k,p in zip(KINDS,rank) if p>0}}
    result = {"split":split, "game_count":len(games), "input_file_sha256":file_hashes, "model_sha256":sha(path),
              "examples":examples}
    for name, subset in (("all_discretionary",records), ("paid_observed", [r for r in records if KINDS[r[1]] in PAID])):
        result[name] = summarize(subset,games)
    write(out,result)


def summarize(records, games):
    names=("conditional_logit","development_marginal","warmed_planner_v5","heuristic")
    per_game={}
    by_kind=Counter(KINDS[row[1]] for row in records)
    correct=np.zeros((len(games),len(names)),dtype=int)
    sizes=np.zeros(len(games),dtype=int)
    correct_kind=np.zeros((len(KINDS),len(names)),dtype=int)
    nll=np.zeros(2)
    for g,truth,choices,losses in records:
        gi=games.index(g)
        matches=np.array(choices)==truth
        sizes[gi]+=1
        correct[gi]+=matches
        correct_kind[truth]+=matches
        nll+=losses
    for i,g in enumerate(games):
        per_game[g]={"n":int(sizes[i]),"correct":{p:int(c) for p,c in zip(names,correct[i])}}
    draws=np.random.default_rng(SEED).integers(len(games),size=(10000,len(games)))
    boot_sizes=sizes[draws].sum(axis=1)
    valid=boot_sizes>0
    boot_acc=correct[draws].sum(axis=1)[valid]/boot_sizes[valid,None]
    methods={}
    for i,k in enumerate(names):
        counts={kind:int(correct_kind[KINDS.index(kind),i]) for kind in KINDS if by_kind[kind]}
        methods[k]={"n_correct":int(correct.sum(axis=0)[i]), "accuracy":float(correct.sum(axis=0)[i]/len(records)),
                    "macro_recall":float(np.mean([v/by_kind[kind] for kind,v in counts.items()])),
                    "nats_log_loss":float(nll[i]/len(records)) if i<2 else None, "correct_by_kind":counts,
                    "accuracy_95":np.quantile(boot_acc[:,i],[.025,.975]).tolist(),
                    "model_minus_reference_accuracy_95":np.quantile(boot_acc[:,0]-boot_acc[:,i],[.025,.975]).tolist()}
    return {"n":len(records),"nonempty_games":int(sum(sizes>0)), "class_counts":by_kind,
            "per_game":per_game,"methods":methods}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("train","score"))
    parser.add_argument("--model",type=Path,default=HERE/"spending-model.json")
    parser.add_argument("--split",choices=("development","holdout"),default="development")
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    if args.mode=="train":
        if args.split!="development":
            parser.error("training uses development only")
        fit(args.model)
    else:
        if args.out is None:
            parser.error("score requires --out")
        evaluate(args.model,args.split,args.out)
