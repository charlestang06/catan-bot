"""Verify every matched assignment and compute terminal-win differences by board."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
from itertools import zip_longest
import json

import numpy as np
from games import ARMS, BOOK, CACHE, HERE, assignments, encode, identity_lock, model_digest, sha, write_file


def first_difference(first, second):
    for a, b in zip_longest(first["windows"], second["windows"]):
        assert a is not None and b is not None
        assert a["turn"] == b["turn"] and a["trace"] == b["trace"], "prefix before a proposal changed"
        if a["offer"] != b["offer"]:
            return a, b
    assert first["winner"] == second["winner"] and first["trace"] == second["trace"]
    return None


def get_game(board, spec, slot, arm, stamp):
    path = CACHE / arm / f"{board}-{slot['seat']}.json.gz"
    with gzip.open(path,"rt") as stream:
        row = json.load(stream)
    assert row["arm"] == arm and row["source"] == stamp
    assert row["board"] == board and row["layout"] == spec["layout"]
    assert all(row[k] == slot[k] for k in ("seat","chance","clockwise"))
    assert row["winner"] in range(4) and row["turns"] >= 1
    return row


def paired_cases(panel):
    book = assignments(panel)
    stamps = {name:identity_lock() for name in ARMS}
    stamps["gate"].update(model_digest())
    for board, spec, slot in book:
        games = {name:get_game(board,spec,slot,name,stamps[name]) for name in ARMS}
        diffs = {}
        for a,b in (("gate","learned"),("learned","v5"),("gate","v5")):
            left,right = (games[n] for n in (a,b))
            assert left["setup"] == right["setup"]
            common = min(len(left["rolls"]),len(right["rolls"]))
            assert common > 0 and left["rolls"][:common] == right["rolls"][:common]
            diff = first_difference(left,right)
            if diff:
                x,y = diff
                if b == "learned":
                    assert x["offer"] is None and x["withheld"] == y["offer"] and x["fallback"] and y["fallback"]
                    send = next(o for o in right["offers"] if o["turn"] == y["turn"])
                    assert send["extra"] and send["trace_before"] == y["trace"]
                    row = dict(turn=x["turn"],trace=x["trace"],offer=y["offer"],hand=x["hand"],public_vp=x["vp"],
                               explanation=x["explanation"],accepted=send["accepted"],first_paid=send["first_spend"],
                               newly_legal=send["newly_legal"])
                    if "observation" in x:
                        row["observation"] = x["observation"]
                else:
                    assert x["offer"] and x["fallback"] and y["offer"] is None
                    row = dict(turn=x["turn"],trace=x["trace"],offer=x["offer"])
                diffs[f"{a}_vs_{b}"] = row
        packed = {}
        for name,game in games.items():
            # Archive all choices and the sampled public view once, with role and inferential identity once per game.
            packed[name] = {k:game[k] for k in ("source","winner","turns","trace","windows","offers")}
            for w in packed[name]["windows"]:
                w.pop("observation",None)
        yield dict(board=board,layout=spec["layout"],seat=slot["seat"],chance=slot["chance"],clockwise=slot["clockwise"],
                   setup=games["v5"]["setup"],dice_prefix_sha256={a:hashlib.sha256(encode(g["rolls"])).hexdigest()
                     for a,g in games.items()},first_differences=diffs,arms=packed)


def one_contrast(rows,left,right):
    by_board = defaultdict(list)
    discord = Counter()
    for row in rows:
        lw,rw = (row["arms"][n]["winner"] == row["seat"] for n in (left,right))
        by_board[row["board"]].append(int(lw)-int(rw))
        discord["both" if lw and rw else "left_only" if lw else "right_only" if rw else "neither"] += 1
    for v in by_board.values():
        assert len(v) in (1,4)
    a = np.asarray([np.mean(by_board[k]) for k in sorted(by_board)])
    ci = None
    if len(a)>1:
        rng = np.random.default_rng(199105934)
        ci = np.quantile(a[rng.integers(len(a),size=(20000,len(a)))].mean(axis=1),[.025,.975]).tolist()
    return dict(assignments=len(rows),boards=len(a),left_wins=discord["left_only"]+discord["both"],
                right_wins=discord["right_only"]+discord["both"],difference=float(a.mean()),whole_board_ci95=ci,
                discordance={k:discord[k] for k in ("left_only","right_only","both","neither")})


def summarize(rows):
    result = dict(assignments=len(rows),boards=len(rows)//4,outcomes=3*len(rows),arms={},contrasts={})
    for name in ARMS:
        games = [r["arms"][name] for r in rows]
        windows = [w for g in games for w in g["windows"]]
        offers = [o for g in games for o in g["offers"]]
        result["arms"][name] = dict(wins=sum(g["winner"] == r["seat"] for g,r in zip(games,rows)),
                                    proposal_windows=len(windows),offers=len(offers),accepted=sum(o["accepted"] for o in offers),
                                    fallback_sent=sum(o["extra"] for o in offers),
                                    fallback_accepted=sum(o["extra"] and o["accepted"] for o in offers),
                                    withheld=sum(bool(w["withheld"]) for w in windows),
                                    ms_median_p95=np.quantile([w["elapsed_ms"] for w in windows],[.5,.95]).tolist())
    for a,b in (("gate","learned"),("learned","v5"),("gate","v5")):
        key=f"{a}_vs_{b}"
        est=one_contrast(rows,a,b)
        est["pool"]={pool:one_contrast([r for r in rows if bool(r["board"]%2)==hybrid],a,b)
                     for pool,hybrid in (("three_v5",False),("v5_and_specialists",True))
                     if any(bool(r["board"]%2)==hybrid for r in rows)}
        est["by_seat"]=[one_contrast([r for r in rows if r["seat"]==i],a,b) for i in range(4)]
        est["first_different_assignments"]=sum(key in r["first_differences"] for r in rows)
        result["contrasts"][key]=est
    changed=[(r,r["first_differences"]["gate_vs_learned"]) for r in rows if "gate_vs_learned" in r["first_differences"]]
    result["first_withheld"] = dict(count=len(changed),original_accepted=sum(d["accepted"] for _,d in changed))
    for part,sel in (("all",changed),("accepted",[(r,d) for r,d in changed if d["accepted"]]),
                     ("declined",[(r,d) for r,d in changed if not d["accepted"]])):
        result["first_withheld"][part] = dict(n=len(sel),
            focal_wins={a:sum(r["arms"][a]["winner"]==r["seat"] for r,d in sel) for a in ("learned","gate")},
            intended_recipient_wins={a:sum(r["arms"][a]["winner"]==d["offer"]["recipient"] for r,d in sel)
                                     for a in ("learned","gate")})
    if changed:
        r,d = changed[0]
        result["first_withheld"]["example"] = {**{k:r[k] for k in ("board","seat","chance","clockwise")},
                                               **{k:v for k,v in d.items() if k!="observation"},
                                               "winners":{n:g["winner"] for n,g in r["arms"].items()}}
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel",choices=["smoke","pilot","confirmation"])
    args=parser.parse_args()
    rows=list(paired_cases(args.panel))
    out=HERE/args.panel
    write_file(out/"cases.jsonl.gz",gzip.compress(b"".join(encode(r)+b"\n" for r in rows),mtime=0))
    result=summarize(rows)
    write_file(out/"summary.json",(json.dumps(result,indent=2)+"\n").encode())
    print(args.panel,result["arms"]["gate"]["wins"],result["contrasts"]["gate_vs_learned"],flush=True)
