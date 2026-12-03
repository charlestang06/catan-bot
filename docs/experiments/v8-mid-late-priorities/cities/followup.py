"""Apply the city-site choice once per board on a disjoint part of the original arena."""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from types import ModuleType
from unittest.mock import patch

import numpy as np
from study import ARENA, HERE, PREVIOUS, PlannerPolicy, forecasts

from tools.fast_paired_study import _configure_worker, _single_thread_environment


def collect(row):
    slot = {k: row[k] for k in ("board", "seat", "field", "layout", "chance")}
    decision = None

    class CityChoice(PlannerPolicy):
        def act(self, view):
            nonlocal decision
            move = super().act(view)
            if decision is None:
                decision = forecasts(view, move, self)
                if decision is not None:
                    return next(
                        a
                        for a in view.legal_actions
                        if a.kind == "BUILD_CITY" and a.target == decision["city_chain"]
                    )
            return move

    focal = CityChoice()
    players = iter([focal, PlannerPolicy(), PlannerPolicy(), PlannerPolicy()])
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = None
    run = ARENA["run_game"]
    with patch.dict("sys.modules", {"candidate": shim}):
        with patch.dict(run.__globals__, {"PlannerPolicy": lambda: next(players)}):
            game, events = run(slot, "stock")
        changed = bool(decision and decision["stock"] != decision["city_chain"])
        if changed:
            stock, original = run(slot, "stock")
            assert ARENA["encode"](stock) == ARENA["encode"](row["stock"])
            assert game["deck"] == stock["deck"]
            assert all(a == b for a, b in zip(game["rolls"], stock["rolls"]))
            first = next((a, b) for a, b in zip(original, events) if a != b)
            for event, arm in zip(first, ("stock", "city_chain"), strict=True):
                assert event[:4] == [decision["version"], decision["turn"], slot["seat"], "act"]
                assert event[4]["kind"] == "BUILD_CITY" and event[4]["target"] == decision[arm]
        else:
            assert ARENA["encode"](game) == ARENA["encode"](row["stock"])
    return {
        **slot,
        "decision": decision,
        "changed": changed,
        "stock_winner": row["stock"]["winner"],
        "city_chain_winner": game["winner"],
        "stock_trace": row["stock"]["trace"],
        "city_chain_trace": game["trace"],
    }


def summarize(rows):
    result = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field in ("all", r["field"])]
        changed = [r for r in group if r["changed"]]
        rng = np.random.default_rng(810641)
        sampled = np.zeros(20000)
        gained = lost = 0
        for lineup in sorted({r["field"] for r in group}):
            for seat in range(4):
                differences = [
                    int(r["city_chain_winner"] == seat) - int(r["stock_winner"] == seat)
                    for r in group
                    if r["seat"] == seat and r["field"] == lineup
                ]
                gained += differences.count(1)
                lost += differences.count(-1)
                sampled += rng.choice(differences, (len(sampled), len(differences))).sum(axis=1)
        result[field] = {
            "boards": len(group),
            "eligible": sum(bool(r["decision"]) for r in group),
            "changed": len(changed),
            "wins": {
                arm: sum(r[arm + "_winner"] == r["seat"] for r in group)
                for arm in ("stock", "city_chain")
            },
            "wins_when_changed": {
                arm: sum(r[arm + "_winner"] == r["seat"] for r in changed)
                for arm in ("stock", "city_chain")
            },
            "gained": gained,
            "lost": lost,
            "paired_delta_pp": 100 * (gained - lost) / len(group),
            "paired_ci95_pp": (np.quantile(sampled, [0.025, 0.975]) * 100 / len(group)).tolist(),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["run", "check"])
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    raw = gzip.decompress((PREVIOUS / "arena/confirmation-games.jsonl.gz").read_bytes())
    assert (
        ARENA["sha"](raw)
        == json.loads((PREVIOUS / "arena/confirmation-summary.json").read_bytes())["journal_sha256"]
    )
    originals = [json.loads(line) for line in raw.splitlines()]
    assert len({r["layout"] for r in originals}) == len(originals) == 512
    selected = originals[128:384]
    path = HERE / "followup-boards.jsonl.gz"
    if args.phase == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = list(pool.map(collect, selected))
        path.write_bytes(gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0))
    journal = gzip.decompress(path.read_bytes())
    rows = [json.loads(line) for line in journal.splitlines()]
    for r, a in zip(rows, selected, strict=True):
        assert r["layout"] == a["layout"] and r["stock_trace"] == a["stock"]["trace"]
    result = {"journal_sha256": ARENA["sha"](journal), "groups": summarize(rows)}
    if args.phase == "run":
        ARENA["dump"](HERE / "followup-summary.json", result)
    else:
        assert json.loads((HERE / "followup-summary.json").read_bytes()) == result
    print(json.dumps(result["groups"]))


if __name__ == "__main__":
    main()
