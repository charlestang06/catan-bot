"""Verify complete assignment coverage, paired results, predicted passes and fixed reruns."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from games import ARMS, BOOK, HERE, MODEL, assignments, encode, identity_lock, model_digest, play, sha, write_file
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer
sys.path.insert(0,str(MODEL))
from pass_model import explain


def price(raw):
    return (raw["recipient"], tuple(raw["give"]), tuple(raw["receive"])) if raw else None


def audit(panel):
    path = HERE / panel / "cases.jsonl.gz"
    with gzip.open(path,"rt") as f:
        rows = [json.loads(line) for line in f]
    lookup = {(r["board"],r["seat"]):r for r in rows}
    specs = {(b,s["seat"]):(p,s) for b,p,s in assignments(panel)}
    assert lookup.keys() == specs.keys() and len(rows)==len(lookup)
    summary = json.loads((HERE/panel/"summary.json").read_bytes())
    source = identity_lock()
    verify_decisions = 0
    identical=0
    for key,r in lookup.items():
        p,s = specs[key]
        assert (p["layout"],s["clockwise"],s["chance"])==(r["layout"],r["clockwise"],r["chance"])
        assert set(r["arms"]) == set(ARMS)
        for name,record in r["arms"].items():
            assert record["source"] == (source | (model_digest() if name=="gate" else {}))
            assert record["winner"] in (0,1,2,3) and record["turns"] >= 1
        difference = r["first_differences"].get("gate_vs_learned")
        if difference:
            assert 0 <= difference["offer"]["recipient"] < 4 and difference["offer"]["recipient"] != key[1]
            positions = []
            for n in ("gate","learned"):
                positions.append(next(w for w in r["arms"][n]["windows"] if w["trace"]==difference["trace"]))
            a,b = positions
            assert a["offer"] is None and price(a["withheld"])==price(b["offer"])==price(difference["offer"])
            assert a["turn"]==b["turn"]==difference["turn"] and a["fallback"] and b["fallback"]
            assert difference["explanation"]["focal_send_minus_pass"] < 0 < difference["explanation"]["recipient_send_minus_pass"]
            if "observation" in difference:
                view=view_from_dict(difference["observation"])
                who,give,receive=price(difference["offer"])
                offer=TradeOffer("audit",view.player_id,who,give,receive)
                assert explain(view,offer)==difference["explanation"], ("repricing",key)
                verify_decisions += 1
        else:
            assert r["arms"]["gate"]["trace"] == r["arms"]["learned"]["trace"]
            identical += 1
    for first,second in (("gate","learned"),("learned","v5"),("gate","v5")):
        counts = []
        n = {"both":0,"neither":0,"left_only":0,"right_only":0}
        for board in sorted({b for b,s in lookup}):
            wins = []
            for seat in range(4):
                a = lookup[board,seat]["arms"]
                aw, bw = a[first]["winner"] == seat, a[second]["winner"] == seat
                wins.append(int(aw)-int(bw))
                n["both" if aw and bw else "left_only" if aw else "right_only" if bw else "neither"] += 1
            counts.append(sum(wins))
        target = summary["contrasts"][f"{first}_vs_{second}"]
        assert n==target["discordance"]
        counts=np.asarray(counts)
        assert np.isclose(float(counts.sum()/(len(counts)*4)),target["difference"])
        if len(counts)>1:
            rng=np.random.default_rng(199105934)
            draws=rng.choice(counts,size=(20000,len(counts)),replace=True)
            assert np.allclose(np.percentile(draws.sum(axis=1)/(4*len(counts)),[2.5,97.5]),target["whole_board_ci95"])
    reruns = []
    first_board=min(b for b,_ in lookup)
    fixed=[(first_board,0)] if len(rows)==4 else [(first_board,0),(first_board+1,1)]
    for key in fixed:
        p,s=specs[key]
        r=lookup[key]
        for n in ARMS:
            fresh=play(key[0],p,s,n)
            assert fresh["trace"]==r["arms"][n]["trace"] and fresh["winner"]==r["arms"][n]["winner"]
            assert fresh["setup"]==r["setup"] and hashlib.sha256(encode(fresh["rolls"])).hexdigest()==r["dice_prefix_sha256"][n]
            assert encode(fresh["offers"])==encode(r["arms"][n]["offers"])
            old_windows=r["arms"][n]["windows"]
            strip=lambda a:{k:v for k,v in a.items() if k not in ("elapsed_ms","observation")}
            assert encode(list(map(strip,fresh["windows"])))==encode(list(map(strip,old_windows)))
            reruns.append({"board":key[0],"seat":key[1],"arm":n,"trace":fresh["trace"],"winner":fresh["winner"]})
    return dict(panel=panel,assignments=len(lookup),paired_outcomes=3*len(lookup),
                identical_gate_learned_traces=identical,repriced_saved_views=verify_decisions,
                cases_sha256=sha(path),summary_sha256=sha(HERE/panel/"summary.json"),prescribed_reruns=reruns)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel",choices=("smoke","pilot","confirmation"))
    args=parser.parse_args()
    out=audit(args.panel)
    write_file(HERE/args.panel/"verification.json",(json.dumps(out,indent=2)+"\n").encode())
    print(out["panel"],out["assignments"],"verified;",len(out["prescribed_reruns"]),"complete reruns")
