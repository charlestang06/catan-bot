"""Audit the recorded trials independently of the policy and simulation runner."""
import hashlib
import json
from itertools import combinations
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
PROTO = json.loads((ROOT / "protocol.json").read_text())
ARMS = ("recipe", "denial")


def bootstrap(values):
    x = np.asarray(values, dtype=float)
    rng = np.random.default_rng(198760)
    means = rng.choice(x, size=(20000, len(x)), replace=True).mean(axis=1)
    return np.quantile(means, [.025, .975]).tolist()


def check_geometry(c):
    v = c["root"]["observation"]
    board = v["board"]
    legal = [a["target"] for a in v["legal_actions"]]
    adj = {frozenset(edge) for edge in board["edges"]}
    pips = [dict(ORE=0, WHEAT=0) for _ in board["vertices"]]
    for tile, vertices in zip(board["tiles"], board["tile_vertices"], strict=True):
        kind, n = tile["resource"], tile["number"]
        if kind in ("WHEAT", "ORE") and n:
            for target in vertices:
                pips[target][kind] += 6 - abs(7-n)
    def flow(a,b):
        return min((pips[a]["ORE"]+pips[b]["ORE"])/3, (pips[a]["WHEAT"]+pips[b]["WHEAT"])/2)
    for option in c["detail"]["candidates"]:
        blocked = option["site"]
        remaining = [j for j in legal if j != blocked and frozenset((j,blocked)) not in adj]
        possible = {(a,b) for a,b in combinations(sorted(remaining),2) if frozenset((a,b)) not in adj}
        example = tuple(sorted(option["maximizing_pair"]))
        assert example in possible and max(flow(a,b) for a,b in possible) == flow(*example) == option["city_ceiling"]
    for setup in c["setup"].values():
        assert [flow(*p) for p in setup["sites"]] == setup["city_flow"]


def verify(role):
    path=ROOT / role
    manifest=json.loads((path/"manifest.json").read_text())
    for k,v in PROTO.items():
        assert manifest[k]==v
    for name in ("study.py","protocol.json","denial.py"):
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==manifest["sources"][name]
    summary=json.loads((path/"summary.json").read_text())
    cases=[json.loads(p.read_text()) for p in sorted((path/"cases").glob("*.json"))]
    ids=PROTO["smoke"] if role=="smoke" else list(range(PROTO["fresh_first"],PROTO["fresh_last"]+1))
    assert [c["board"] for c in cases]==ids
    domains=PROTO["domains"][:1] if role=="smoke" else PROTO["domains"]
    # Validate summaries conditional on actual switches; agrees are accelerated exact zeros.
    deltas, observed, pair_deltas, latency = [],[],[],[]
    timings = {arm: [] for arm in ARMS}
    focal_wins={arm:0 for arm in ARMS}
    checked_rolls=0
    games=0
    for c in cases:
        d=c["detail"]
        candidates=d["candidates"]
        recipe=max(candidates,key=lambda x:x["recipe_score"])
        eligible=[x for x in candidates if recipe["recipe_score"]-x["recipe_score"]<=2]
        best=min(eligible,key=lambda x:(x["city_ceiling_sixths"],-x["recipe_score"],x!=recipe))
        nominee=best if recipe["city_ceiling_sixths"]-best["city_ceiling_sixths"] >= 2 else recipe
        assert d["recipe"]==recipe and d["nominee"]==nominee and d["switch"]==(nominee!=recipe)
        latency.append(c["score_ms"])
        if d["switch"] or role=="smoke":
            assert [t["domain"] for t in c["tapes"]]==domains
            check_geometry(c)
            base, alt = (c["setup"][arm]["trace"] for arm in ARMS)
            assert base[:4]==alt[:4]
            assert base[4][-1]==recipe["site"] and alt[4][-1]==nominee["site"]
        else:
            assert c["tapes"]==[] and set(c["setup"])=={"recipe"}
        differences=[]
        for t in c["tapes"]:
            key=f"{c['board']}:{t['domain']}:2".encode()
            assert int.from_bytes(hashlib.blake2b(key,digest_size=8).digest())==t["seed"]
            a,b=(t["outcomes"][arm] for arm in ARMS)
            assert a["rolls"] and b["rolls"]
            overlap=min(len(a["rolls"]),len(b["rolls"]))
            assert a["rolls"][:overlap]==b["rolls"][:overlap]
            checked_rolls+=overlap
            for arm, row in zip(ARMS,(a,b),strict=True):
                assert row["winner"] in range(4) and row["won"]==(row["winner"]==2)
                assert row["steps"]>0 and len(row["trace_sha256"])==64
                assert not row["won"] or row["focal_vp"]>=10
                if d["switch"]:
                    focal_wins[arm]+=row["won"]
                    times=[row["first"][k] for k in ("2:BUILD_CITY","2:BUILD_SETTLEMENT") if k in row["first"]]
                    timings[arm].append(min(times,default=float("inf")))
            if not d["switch"]:
                assert a["trace_sha256"]==b["trace_sha256"] and a["winner"]==b["winner"]
            else:
                differences.append(int(b["won"])-int(a["won"]))
            games+=2
        if differences:
            pair_deltas.extend(differences)
            observed.append(np.mean(differences))
        deltas.append(float(np.mean(differences)) if differences else 0.)
    assert games==summary["games_executed"] and len(observed)==summary["changed"]
    assert pair_deltas.count(1)==summary["paired"]["won_gained"]
    assert pair_deltas.count(-1)==summary["paired"]["won_lost"]
    for name,vals in (("conditional",observed),("all_board",deltas)):
        assert np.isclose(np.mean(vals), summary["paired"][name])
        assert np.allclose(bootstrap(vals),summary["paired"][name+"_95"])
    metrics={}
    for arm in ARMS:
        times=np.array(timings[arm])
        assert np.sum(times<=32)==summary[arm]["focal_point_32"]
        assert focal_wins[arm]==summary[arm]["focal_wins"]
        metrics[arm]={"by_16":int(np.sum(times<=16)),"by_32":int(np.sum(times<=32)),
                      "ever":int(np.isfinite(times).sum()),"capped_mean_rolls_32":np.minimum(times,32).mean()}
    assert np.allclose(np.percentile(latency,[50,95]),summary["latency_ms_median_p95"])
    return {"boards_verified":len(cases),"games_verified":games,"shared_rolls_verified":checked_rolls,
            "changed_pairs_verified":len(pair_deltas),"first_new_focal_city_or_settlement":metrics,
            "latency_ms_median_p95":np.percentile(latency,[50,95]).tolist()}


if __name__=="__main__":
    out={role:verify(role) for role in ("smoke","pilot")}
    (ROOT/"panel-verification.json").write_text(json.dumps(out,sort_keys=True,indent=2)+"\n")
