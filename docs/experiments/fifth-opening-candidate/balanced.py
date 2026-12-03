"""Supplementary fifth candidate selected on the fixed recipe-plus-fallback score.

Run `balanced.py trigger PRIMARY_RUN`, `balanced.py smoke OUTPUT --workers 4`,
`balanced.py fresh OUTPUT --workers 6`, or `balanced.py verify EXISTING_OUTPUT`.
"""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from multiprocessing import get_context
from pathlib import Path
from statistics import mean
from time import perf_counter
from unittest.mock import patch

import numpy as np

import fallback
import harness

HERE = Path(__file__).resolve().parent
PROTOCOL = HERE / "balanced-protocol.json"
CONTROLS = ("recipe", "slate4", "recipe5")
ARMS = (*CONTROLS, "balanced5")
TIME_FIELDS = ("first_spend_roll", "first_point_roll", "second_point_roll")


def load(path):
    return json.loads(path.read_text())


def sources():
    return {**harness.sources(PROTOCOL), "balanced": harness.sha(Path(__file__))}


def composite_nominee(selection, menu):
    slate = selection["slate4"]
    score = lambda v: selection["candidates"][str(v)]["score"]
    extra = max((v for v in menu if v not in slate), key=score)
    return extra, max([*slate, extra], key=score)


def selector(view, raw):
    result = fallback.evaluate_root(view, raw)
    start = perf_counter()
    nominee, chosen = composite_nominee(result, (a.target for a in view.legal_actions))
    # The shared runner validates one extra experimental slot. Inside this
    # worker that slot holds the balanced rule. All serialized names are explicit.
    result["fallback_extra"] = nominee
    result["arms"]["fallback5"] = chosen
    result["arm_ms"]["fallback5"] += 1000 * (perf_counter() - start)
    return result


def assignment(job):
    board, seat, domain, smoke = job
    with patch.object(harness, "evaluate_root", selector):
        case = harness.simulate_assignment(board, seat, domain, replay_identity=smoke)
    selection = case["selection"]
    selection["balanced_extra"] = selection.pop("fallback_extra")
    for record in (selection["arms"], selection["arm_ms"], case["arms"]):
        record["balanced5"] = record.pop("fallback5")
    return case


def public_trigger(folder):
    primary = load(folder / "manifest.json")
    assert primary["role"] == "fresh" and len(primary["boards"]) == 32
    required = {(b, s) for b in primary["boards"] for s in range(4)}
    seen, better, missed = set(), 0, 0
    for file in sorted((folder / "cases").glob("*.json")):
        case = load(file)
        key = case["board"], case["seat"]
        assert key in required - seen
        seen.add(key)
        # Only public menu scores and nominees enter the trigger.
        choices = case["selection"]
        scores = choices["candidates"]
        score = lambda v: scores[str(v)]["score"]
        outside = [int(v) for v in scores if int(v) not in choices["slate4"]]
        omitted_score = max(map(score, outside))
        if omitted_score > max(map(score, choices["slate4"])):
            better += 1
            missed += score(choices["arms"]["fallback5"]) < omitted_score
    assert seen == required
    return {"boards": len(primary["boards"]), "menus": len(seen),
            "outside_strictly_better": better, "fallback5_missed_maximum": missed,
            "pass": better >= 8 and missed >= 4, "protocol_sha256": harness.sha(PROTOCOL)}


def verify_case(case, domain):
    seat, seed = case["seat"], harness._key(case["board"], domain, case["seat"])
    root = case["root"]["observation"]
    choice = case["selection"]
    assert set(case["arms"]) == set(choice["arms"]) == set(ARMS)
    assert "fallback_extra" not in choice and case["domain"] == domain and case["chance_seed"] == seed
    menu = [a["target"] for a in root["legal_actions"]]
    four = choice["slate4"]
    score = lambda v: choice["candidates"][str(v)]["score"]
    recipe = lambda v: choice["candidates"][str(v)]["recipe"]
    remaining = [v for v in menu if v not in four]
    assert set(map(int, choice["candidates"])) == set(menu)
    assert len(set(four)) == 4 and len(four) == 4
    assert max(remaining, key=score) == choice["balanced_extra"]
    assert max(remaining, key=recipe) == choice["recipe_extra"]
    assert choice["arms"]["recipe"] == max(four, key=recipe)
    assert choice["arms"]["slate4"] == max(four, key=score)
    assert choice["arms"]["recipe5"] == max([*four, choice["recipe_extra"]], key=score)
    assert choice["arms"]["balanced5"] == max([*four, choice["balanced_extra"]], key=score)
    reference = case["arms"]["recipe"]
    outcomes = case["outcomes"]
    assert set(outcomes) == {a["branch"] for a in case["arms"].values()}
    for arm in ARMS:
        record = case["arms"][arm]
        actual = record["setup"]
        nominal = record["nominal_setup"]
        assert actual[:2*seat] == nominal[:2*seat] == reference["setup"][:2*seat]
        assert len(actual) == len(nominal) == 16
        assert record["first_site"] == record["nominal_pair"][0] == choice["arms"][arm]
        assert record["nominal_roads"][0] == choice["candidates"][str(record["first_site"])]["road"]
        assert record["pair"] == [v for i,k,v in actual if i==seat and k=="BUILD_INITIAL_SETTLEMENT"]
        assert dict(zip(record["nominal_pair"],record["nominal_roads"],strict=True)) == dict(
            zip(record["pair"],record["roads"],strict=True))
        if seat != 3:
            assert actual == nominal
        assert record["branch"] == hashlib.sha256(harness.encode(actual).encode()).hexdigest()
        outcome = outcomes[record["branch"]]
        base = outcomes[reference["branch"]]
        common = min(len(base["rolls"]),len(outcome["rolls"]))
        assert common and outcome["rolls"][:common] == base["rolls"][:common]
        assert outcome["chance_seed"] == seed and outcome["winner"] in range(4)
        assert outcome["won"] == (outcome["winner"] == seat)
        assert not outcome["won"] or outcome["focal_vp"] >= 10


def analyze(folder):
    manifest = load(folder / "manifest.json")
    p = load(PROTOCOL)
    assert manifest["protocol"] == p and manifest["sources"] == sources()
    role, domain = manifest["role"], p["chance_domain"]
    boards = p[role+"_boards"]
    rows = [load(path) for path in sorted((folder/"cases").glob("*.json"))]
    assert [(r["board"],r["seat"]) for r in rows] == [(b,s) for b in boards for s in p["seats"]]
    for row in rows:
        verify_case(row, domain)
    def result(row, arm):
        return row["outcomes"][row["arms"][arm]["branch"]]
    wins = {arm:sum(result(r,arm)["won"] for r in rows) for arm in ARMS}
    contrasts = {}
    n = len(boards)
    draws = np.random.default_rng(198814).integers(n, size=(20000,n))
    for other in CONTROLS:
        by_board = defaultdict(list)
        for r in rows:
            by_board[r["board"]].append(int(result(r,"balanced5")["won"]) - int(result(r,other)["won"]))
        differences = [z for vs in by_board.values() for z in vs]
        means = np.array([mean(by_board[b]) for b in boards])
        interval = np.quantile(means[draws].mean(axis=1),[.025,.975]).tolist() if n >= 8 else None
        contrasts[other] = {"gains":differences.count(1), "losses":differences.count(-1),
                            "mean":float(means.mean()), "board_bootstrap_95":interval,
                            "changed_setups":sum(r["arms"][other]["branch"] != r["arms"]["balanced5"]["branch"]
                                                for r in rows)}
    metrics = {}
    for arm in ARMS:
        results = [result(r,arm) for r in rows]
        latencies = [r["live_recipe_ms"] if arm=="recipe" else r["selection"]["arm_ms"][arm] for r in rows]
        metrics[arm] = {
            "decision_ms_median_p95": np.percentile(latencies,[50,95]).tolist(),
            "initial_pair_swaps": sum(r["arms"][arm]["pair"] != r["arms"][arm]["nominal_pair"] for r in rows),
            "targets": {
                "post_setup_ports": sum((r["arms"][arm]["candidate_target"]["harbor_settled_roll"] or 0)>0 for r in rows),
                "ports_with_attributable_trade": sum(r["arms"][arm]["candidate_target"]["attributable_trade_roll"]
                                                    is not None for r in rows),
            },
            **{k:{"by_32":sum(o[k] is not None and o[k]<=32 for o in results),
                  "capped_mean_32":mean(min(32,o[k]) if o[k] is not None else 32 for o in results)}
               for k in TIME_FIELDS},
        }
    chosen = [r for r in rows if r["selection"]["balanced_extra"] == r["selection"]["arms"]["balanced5"]]
    changed = [r for r in rows if r["arms"]["balanced5"]["branch"] != r["arms"]["slate4"]["branch"]]
    examples = {}
    for key, cases in (("first_change",changed),
                       ("first_gain",[r for r in changed if result(r,"balanced5")["won"] > result(r,"slate4")["won"]]),
                       ("first_loss",[r for r in changed if result(r,"balanced5")["won"] < result(r,"slate4")["won"]])):
        if cases:
            r = cases[0]
            examples[key] = {"board":r["board"],"seat":r["seat"]+1,
                             "nominal_first":r["selection"]["arms"],
                             "winner":{a:result(r,a)["winner"]+1 for a in ARMS}}
    return {"boards":n,"assignments":len(rows),"wins":wins,"balanced5_selected_extra":len(chosen),
            "by_seat_selected_extra":{str(s+1):sum(r["seat"] == s for r in chosen) for s in range(4)},
            "unique_continuations":sum(len(r["outcomes"]) for r in rows),
            "games_executed":sum(r["games_executed"] for r in rows), "metrics":metrics,
            "comparisons_balanced5_versus":contrasts,"examples":examples}


def run(role, out, workers):
    p = load(PROTOCOL)
    baseline = sources()
    out.mkdir(parents=True, exist_ok=False)
    (out/"cases").mkdir()
    harness.write(out/"manifest.json",{"role":role, "arms":ARMS, "protocol":p, "sources":baseline,
                                       "workers":workers, "engine":harness.verify_engine_installation()})
    jobs = [(b,s,p["chance_domain"],role=="smoke") for b in p[role+"_boards"] for s in p["seats"]]
    with harness._single_thread_environment(), ProcessPoolExecutor(max_workers=workers,
             mp_context=get_context("spawn"), initializer=harness._configure_worker) as pool:
        for i,case in enumerate(pool.map(assignment,jobs),1):
            harness.write(out/"cases"/f"{case['board']}-{case['seat']+1}.json",case)
            if i % 16 == 0 or i==len(jobs):
                print(f"{role}: {i}/{len(jobs)} assignments",flush=True)
    assert sources() == baseline
    summary = analyze(out)
    harness.write(out/"summary.json",summary)
    print(summary["wins"],summary["balanced5_selected_extra"],flush=True)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role",choices=("smoke","fresh","verify","trigger"))
    parser.add_argument("folder",type=Path)
    parser.add_argument("--workers",type=int,default=4)
    args=parser.parse_args()
    if args.role=="verify":
        report=analyze(args.folder)
        assert report == load(args.folder/"summary.json")
        print(f"Verified {report['assignments']} assignments")
    elif args.role=="trigger":
        print(json.dumps(public_trigger(args.folder),indent=2))
    else:
        run(args.role,args.folder,args.workers)
