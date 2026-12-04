"""Evaluate four-seat post-award forecasts against independent native futures."""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
PLANS = ("stock", "city", "site")


def rows(name):
    return list(
        map(json.loads, gzip.decompress((HERE / f"{name}.jsonl.gz").read_bytes()).splitlines())
    )


def rate(winners):
    return [winners.count(i) / len(winners) for i in range(4)]


def evaluate(n, q):
    out = {}
    for plan in PLANS:
        future = [f[plan]["winner"] for f in n["futures"]]
        actual = rate(future)
        if q.get("fallback"):
            out[plan] = {"actual": actual}
            continue
        pred = rate([w["winners"][plan] for w in q["worlds"]])
        out[plan] = {
            "actual": actual,
            "predicted": pred,
            "brier": mean(
                sum((p - int(j == winner)) ** 2 for j, p in enumerate(pred)) for winner in future
            ),
            "focal_error": pred[n["seat"]] - actual[n["seat"]],
        }
    return {
        "board": n["board"],
        "seat": n["seat"],
        "historical": n["historical"],
        "choice": q["plan"],
        "fallback": q.get("fallback"),
        "plans": out,
    }


def group(items):
    ok = [r for r in items if not r["fallback"]]
    checks = {}
    for arm in PLANS:
        if not ok:
            break
        checks[arm] = {
            "four_seat_brier": mean(r["plans"][arm]["brier"] for r in ok),
            "predicted_focal_win": mean(r["plans"][arm]["predicted"][r["seat"]] for r in ok),
            "actual_focal_win": mean(r["plans"][arm]["actual"][r["seat"]] for r in ok),
        }
    return {
        "roots": len(items),
        "forecastable": len(ok),
        "choices": dict(Counter(r["choice"] for r in items)),
        "forecasts": checks,
    }


def examples(native, root):
    transfers = [
        r
        for r in native
        if not r["historical"] and root[r["board"]]["award"]["previous"] is not None
    ]
    priority = transfers + [r for r in native if not r["historical"] and r not in transfers]
    found = {}
    for n in priority:
        for f in n["futures"]:
            for plan in ("city", "site"):
                before, after = f["stock"], f[plan]
                gain = int(after["winner"] == n["seat"]) - int(before["winner"] == n["seat"])
                k = plan + ("_gain" if gain == 1 else "_loss" if gain == -1 else "_opponent_switch")
                if k in found or before["winner"] == after["winner"]:
                    continue
                first = next(x for x in after["spending"] if "stock" in x)
                found[k] = {
                    "board": n["board"],
                    "seat": n["seat"],
                    "seed": f["seed"],
                    "first_change": first,
                    "stock_winner": before["winner"],
                    "stock_end": before["turn"],
                    "plan_winner": after["winner"],
                    "plan_end": after["turn"],
                }
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("write", "verify"))
    args = parser.parse_args()
    raw = rows("native")
    public = {r["board"]: r["quote"] for r in rows("public")}
    roots = {r["board"]: r for r in rows("screen")}
    result = [evaluate(r, public[r["board"]]) for r in raw]
    fresh = [r for r in result if not r["historical"]]
    report = {
        "fresh": group(fresh),
        "historical": group([r for r in result if r["historical"]]),
        "by_root": result,
        "examples": examples(raw, roots),
    }
    dest = HERE / "forecasts.json"
    if args.phase == "write":
        dest.write_text(json.dumps(report, indent=2) + "\n")
    else:
        assert report == json.loads(dest.read_bytes())
    print(report["fresh"])


if __name__ == "__main__":
    main()
