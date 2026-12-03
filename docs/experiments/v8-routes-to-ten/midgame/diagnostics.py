"""Score matched decision futures and agreement with the two-point comparator."""

import argparse
import gzip
import json
from collections import Counter
from statistics import median

import study


def outcomes(rows, arm, base):
    delta = [int(r[arm]["winner"] == r["seat"]) - int(r[base]["winner"] == r["seat"]) for r in rows]
    return {
        "pairs": len(rows),
        "base_wins": sum(r[base]["winner"] == r["seat"] for r in rows),
        "wins": sum(r[arm]["winner"] == r["seat"] for r in rows),
        "gained": delta.count(1),
        "lost": delta.count(-1),
        "clock_better_two": sum(
            (
                r[arm]["delivery"]["two_points"]
                if r[arm]["delivery"]["two_points"] is not None
                else 1e6
            )
            < (
                r[arm]["stock_delivery_same_target"]["two_points"]
                if r[arm]["stock_delivery_same_target"]["two_points"] is not None
                else 1e6
            )
            for r in rows
            if r[arm]["root"]
        ),
    }


def extra(rows):
    return {
        "games": len(rows),
        "started": sum(r["selected_state_reached"] for r in rows),
        "executed_any_named_purchase": sum(bool(r["purchases"]) for r in rows),
        "additional_action_changed": sum(any(x["changed"] for x in r["purchases"]) for r in rows),
        "named_purchase_scored": sum(r["extra_project_scored"] for r in rows),
        "terminal_wins": sum(r["terminal_win"] for r in rows),
        "extra_wins": sum(r["third_win"] for r in rows),
        "wins_gained": sum(r["third_win"] and not r["terminal_win"] for r in rows),
        "wins_lost": sum(r["terminal_win"] and not r["third_win"] for r in rows),
    }


def analyse():
    rows = study.read("screen")
    roots = [r for r in rows if r["terminal"]["root"]]
    expected = roots[:4]
    suffixes = [
        json.loads(s)
        for s in gzip.decompress((study.HERE / "forks.jsonl.gz").read_bytes()).splitlines()
    ]
    assert [(r["board"], r["suffix_chance"]) for r in suffixes] == [
        (r["board"], study.ARENA["_key"](r["board"], 811262, j)) for r in expected for j in range(2)
    ]
    for original in expected:
        assert all(
            r["terminal"]["root"] == original["terminal"]["root"]
            for r in suffixes
            if r["board"] == original["board"]
        )
    extended = json.loads((study.HERE / "third-point.json").read_bytes())
    assert len(extended) == 1 + len(expected) + len(suffixes)
    for row in extended[1:]:
        parent = next(
            r
            for r in [*expected, *suffixes]
            if (r["board"], r.get("suffix_chance")) == (row["board"], row["suffix"])
        )
        assert row["terminal_win"] == (parent["terminal"]["winner"] == parent["seat"])
        assert (row["trace"] != parent["terminal"]["trace"]) == any(
            move["changed"] for move in row["purchases"]
        )
    exact = json.loads((study.HERE / "archive-forks.json").read_bytes())
    assert len(exact) == 5 and all(
        r["root"]["version"] == 140
        and r["modes"]["fast"]["trace"] == r["modes"]["terminal"]["trace"]
        for r in exact
    )
    agreement = Counter()
    for row in rows:
        a = row["fast"]["root"]
        b = row["terminal"]["root"]
        if a and b:
            agreement["both_root"] += 1
            if a["version"] == b["version"]:
                agreement["same_root"] += 1
                agreement["same_root_and_first_action"] += int(a["selected"] == b["selected"])
        if a and not b:
            agreement["fast_only"] += 1
        if b and not a:
            agreement["terminal_only"] += 1
    deltas = [r["terminal"]["root"]["before"] - r["terminal"]["root"]["after"] for r in roots]
    return {
        "screen_agreement": dict(agreement),
        "terminal_changes": len(roots),
        "median_projected_improvement_turns": median(deltas) if deltas else None,
        "forecast_finite_on_both": sum(
            r["terminal"]["root"]["stock_projection"].get("estimated_finish") is not None
            and r["terminal"]["root"]["selected_projection"].get("estimated_finish") is not None
            for r in roots
        ),
        "alternate_futures_terminal_vs_stock": outcomes(suffixes, "terminal", "stock"),
        "additional_scoring_purchase": {
            "archive_original": extra(extended[:1]),
            "fresh_original": extra(extended[1 : 1 + len(expected)]),
            "fresh_alternate_futures": extra(extended[1 + len(expected) :]),
        },
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("run", "check"))
    mode = p.parse_args().phase
    path = study.HERE / "continuation-summary.json"
    result = analyse()
    if mode == "run":
        study.ARENA["dump"](path, result)
    else:
        assert result == json.loads(path.read_bytes())
    print(json.dumps(result))
