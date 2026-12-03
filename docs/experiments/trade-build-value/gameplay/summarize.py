"""Analyze only completed panels with all assigned seats, using paired board resampling."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
METRICS = ("v5", "learned", "full", "terms", "prior")
CONTRASTS = (("full", "learned"), ("full", "v5"), ("learned", "v5"),
             ("full", "terms"), ("full", "prior"), ("terms", "prior"))
CLASSES = ("BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD", "no_build")


def effect(data):
    return sum(v for _, v in data) / len(data) if data else None


def interval(delta, board_count):
    if board_count < 2:
        return None
    rng = np.random.default_rng(198964301)
    # Chunking caps memory while preserving the generator's original draw order.
    draws = np.concatenate([delta[rng.integers(board_count, size=(1000, board_count))].mean(axis=1)
                            for _ in range(20)])
    return np.quantile(draws, [.025, .975]).tolist()


def contrast(rows, left, right, *, subgroups=True):
    valid = [r for r in rows if left in r["arms"] and right in r["arms"]]
    if not valid:
        return None
    by_board = defaultdict(list)
    discord = Counter()
    left_wins, right_wins = 0, 0
    for r in valid:
        a, b = (int(r["arms"][name]["won"]) for name in (left, right))
        by_board[r["board"]].append((r["seat"], a-b))
        discord[("both" if b else "left_only") if a else ("right_only" if b else "neither")] += 1
        left_wins += a
        right_wins += b
    boards = sorted(by_board)
    assert all(sorted(i for i,_ in by_board[b]) == list(range(4)) for b in boards)
    delta = np.array([effect(by_board[b]) for b in boards])
    out = dict(boards=len(boards), assignments=len(valid), left_wins=left_wins, right_wins=right_wins,
               discordance={k: discord[k] for k in ("both", "left_only", "right_only", "neither")},
               delta=float(delta.mean()), whole_board_ci95=interval(delta, len(boards)),
               whole_board_sd=float(delta.std(ddof=1)) if len(boards) > 1 else None)
    if subgroups:
        out["by_pool"] = {pool: contrast([r for r in valid if r["clockwise"].count("planner") == planners],
                                        left, right, subgroups=False)
                          for pool, planners in [("all_v5", 3), ("hybrid", 1)]}
        out["by_seat"] = []
        for i in range(4):
            rs = [r for r in valid if r["seat"] == i]
            a = sum(r["arms"][left]["won"] for r in rs)
            b = sum(r["arms"][right]["won"] for r in rs)
            out["by_seat"].append(dict(seat=i, games=len(rs), left_wins=a, right_wins=b, delta=(a-b)/len(rs)))
    return out


def calibration(board_runs):
    modes = ("history", "terms", "prior")
    labels = Counter()
    levels = {m: np.zeros((5, 3)) for m in modes}
    totals = {m: np.zeros(3) for m in modes}
    per_board = defaultdict(lambda: np.zeros((3, 4)))
    censored = 0
    for board, run in board_runs:
        for o in run["offers"]:
            if not (o["extra"] and o["accepted"] and "predictions" in o):
                continue
            kind = o["first_observed_build"]
            if kind is None and run["turns"] == o["turn"]:
                censored += 1
                continue
            true = CLASSES.index(kind or "no_build")
            y = np.eye(5)[true]
            labels[CLASSES[true]] += 1
            for idx, mode in enumerate(modes):
                p = np.asarray(o["predictions"][mode])
                if p.shape != (5,) or np.any(p <= 0) or abs(float(sum(p)) - 1) > 1e-10:
                    raise ValueError("invalid forecast")
                scores = np.asarray([-np.log(p[true]), float(np.square(p-y).sum()), int(p.argmax() == true)])
                totals[mode] += scores
                per_board[board][idx] += [1, *scores]
                group = min(int(p.max() * 5), 4)
                levels[mode][group] += [1, p.max(), int(p.argmax() == true)]
    n = sum(labels.values())
    detail = {}
    for mode in modes:
        if n:
            logloss, brier, accuracy = totals[mode] / n
            detail[mode] = dict(n=n, log_loss=float(logloss), brier=float(brier), accuracy=float(accuracy),
                                top_probability_bins=[dict(lower=i/5, count=int(x[0]),
                                mean_probability=float(x[1]/x[0]), accuracy=float(x[2]/x[0]))
                                for i, x in enumerate(levels[mode]) if x[0]])
    # Resample all assigned boards, including those with zero qualifying deals.
    boards = sorted({board for board, _ in board_runs})
    paired = {}
    if n and len(boards) > 1:
        cubes = np.asarray([per_board[b] for b in boards])
        rng = np.random.default_rng(198964302)
        boot = []
        for _ in range(20):
            indices = rng.integers(len(boards), size=(1000, len(boards)))
            sums = cubes[indices].sum(axis=1)
            keep = sums[:, 0, 0] > 0
            if keep.any():
                boot.append(sums[keep, :, 1:] / sums[keep, :, 0, None])
        sampled = np.concatenate(boot)
        for a,b in ((0,1), (0,2), (1,2)):
            bounds = np.quantile(sampled[:,a] - sampled[:,b], [.025,.975], axis=0)
            paired[f"{modes[a]}_minus_{modes[b]}"] = {
                metric: dict(difference=float((totals[modes[a]][i]-totals[modes[b]][i]) / n),
                             whole_board_ci95=bounds[:,i].tolist())
                for i,metric in enumerate(("log_loss","brier","accuracy"))}
    return {"labels": dict(labels), "censored_terminal": censored, "forecasts": detail,
            "same_deals_paired_differences": paired}


def arm_stats(rows, name):
    runs = [r["arms"][name] for r in rows if name in r["arms"]]
    if not runs:
        return None
    times = [ms for run in runs for ms in run["latencies"]]
    offers = [o for run in runs for o in run["offers"]]
    extra = [o for o in offers if o["extra"]]
    accepted = [o for o in extra if o["accepted"]]
    covered = [r["covered"] for r in runs if "covered" in r]
    return {"games": len(runs), "wins": sum(r["won"] for r in runs), "windows": len(times),
            "prefix_known_windows": sum(covered) if covered else None,
            "sent": len(offers), "accepted": sum(o["accepted"] for o in offers),
            "fallback_sent": len(extra), "fallback_accepted": len(accepted),
            "first_paid_after_accepted_extra": dict(Counter(o["first_spend"] or "none" for o in accepted)),
            "first_paid_newly_funded": sum(o["first_spend"] in o["newly_legal"] for o in accepted),
            "proposal_ms_median_p95": np.quantile(times, [.5, .95]).tolist(),
            "tracker_ms_total": sum(r.get("tracker_total_ms", 0.0) for r in runs) if covered else None,
            "forecast_transfer": calibration([(r["board"], r["arms"][name]) for r in rows if name in r["arms"]]) if extra else None}


def changed(rows, left, right):
    key = f"{left}_minus_{right}"
    pairs = [r for r in rows if left in r["arms"] and right in r["arms"]]
    changes = [(r, r["first_changes"][key]) for r in pairs if key in r["first_changes"]]
    only = Counter()
    conversion = {name: Counter() for name in (left, right)}
    for r, record in changes:
        a,b=(record["offers"][n] for n in (left, right))
        price=(a["give"],a["receive"]) != (b["give"],b["receive"])
        partner=a["recipient"]!=b["recipient"]
        only["resource_terms_and_partner" if price and partner else "resource_terms_only" if price else "partner_only"]+=1
        for name in (left, right):
            o=next(o for o in r["arms"][name]["offers"] if o["turn"]==record["turn"])
            assert o["trace_before"]==record["trace"] and o["extra"]
            conversion[name]["accepted"]+=o["accepted"]
            conversion[name]["subsequent_paid_newly_funded"]+=o["first_spend"] in o["newly_legal"]
    return {"assignments":len(pairs), "different":len(changes), "kind":dict(only),
            "at_first_difference":{n:dict(v) for n,v in conversion.items()}}


def summarize(panel):
    with gzip.open(HERE/panel/"cases.jsonl.gz", "rt") as f:
        rows = [json.loads(line) for line in f]
    book = json.loads((HERE/"boards.json").read_text())["boards"]
    expect = {(int(b),s["seat"]) for b,x in book.items() if x["panel"]==panel for s in x["slots"]}
    assert len(rows) == len(expect) and {(r["board"],r["seat"]) for r in rows} == expect
    out = {"panel": panel, "boards": len(rows)//4, "assignments": len(rows),
           "arm_games": sum(len(r["arms"]) for r in rows),
           "arms": {n:x for n in METRICS if (x := arm_stats(rows,n)) is not None},
           "contrasts": {f"{a}_minus_{b}":x for a,b in CONTRASTS if (x := contrast(rows,a,b)) is not None},
           "first_changed": {f"{a}_minus_{b}":changed(rows,a,b) for a,b in CONTRASTS
                             if b!="v5" and any(a in r["arms"] and b in r["arms"] for r in rows)}}
    if panel == "confirmation":
        # All five columns use the same previously sealed board subset.
        subset = [r for r in rows if "prior" in r["arms"]]
        out["attribution_panel"] = {
            "boards": len(subset)//4, "assignments": len(subset),
            "wins": {name: sum(r["arms"][name]["won"] for r in subset) for name in METRICS},
            "vs_learned": {name: contrast(subset, name, "learned", subgroups=False)
                           for name in ("full", "terms", "prior")},
        }
    (HERE/panel/"summary.json").write_text(json.dumps(out, indent=2, allow_nan=False)+"\n")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("panel", choices=("smoke","pilot","confirmation"))
    args = parser.parse_args()
    result = summarize(args.panel)
    print(args.panel, result["assignments"], "matched assignments;", result["arm_games"], "arm-games")
