"""Learn a public multi-rotation countdown, then test using it to select a midgame route."""

import argparse
import gzip
import json
import runpy
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

import numpy as np

from colonist_rl.planner.monopoly_policy import _unseen_development
from colonist_rl.race_ssl import public_forecast_view
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
PREV = HERE.parents[1] / "v8-strategic-continuations"
SCORE = runpy.run_path(str(PREV / "forecast/score.py"))
CAP = runpy.run_path(str(PREV / "forecast/capture.py"))
with patch.object(sys, "path", [str(HERE.parent / "midgame"), *sys.path]):
    MID = runpy.run_path(str(HERE.parent / "midgame/study.py"))
ARENA = MID["ARENA"]
HORIZONS = (1, 3, 6, 10, 14)
ARMS = ("stock", "terminal", "deadline")


def labels(boards, h):
    return np.array(
        [
            b["final_class"] if len(b["ends"]) - j <= h else 0
            for b in boards
            for j in range(len(b["ends"]))
        ]
    )


def curves(x, models):
    raw = [1 - SCORE["fitted"](models[str(h)], x, "routes")[:, 0] for h in HORIZONS]
    return np.maximum.accumulate(np.column_stack(raw), axis=1)


def train():
    records = list(
        map(
            json.loads,
            gzip.decompress((PREV / "forecast/end-turns.jsonl.gz").read_bytes()).splitlines(),
        )
    )
    train, test = records[:384], records[384:]
    x, _, _, groups = SCORE["unpack"](train)
    z, _, _, tg = SCORE["unpack"](test)
    models = {str(h): SCORE["train"](x, labels(train, h), groups, "routes", 8) for h in HORIZONS}
    old = json.loads((PREV / "forecast/results.json").read_bytes())["models"]["routes"]
    assert np.allclose(models["1"]["beta"], old["beta"])
    predicted = curves(z, models)
    output = {}
    for j, h in enumerate(HORIZONS):
        event = (labels(test, h) > 0).astype(int)
        static = 1 - (1 - predicted[:, 0]) ** h

        def brier(p, outcome):
            err = (p - outcome) ** 2
            return np.bincount(tg, weights=err) / np.bincount(tg)

        diff = brier(predicted[:, j], event) - brier(static, event)
        rng = np.random.default_rng(811290)
        ci = np.quantile(rng.choice(diff, (12000, len(diff))).mean(axis=1), [0.025, 0.975])
        output[str(h)] = {
            "observed_rival_finishes": int(event.sum()),
            "observed_share": float(event.mean()),
            "forecast_mean": float(predicted[:, j].mean()),
            "constant_risk_mean": float(static.mean()),
            "brier": float(brier(predicted[:, j], event).mean()),
            "constant_risk_brier": float(brier(static, event).mean()),
            "difference_ci95_by_board": ci.tolist(),
        }
    return {
        "coefficients": models,
        "evaluation": output,
        "training_boards": len(train),
        "heldout_boards": len(test),
        "heldout_turns": len(z),
    }


@lru_cache
def models():
    return json.loads((HERE / "forecast.json").read_bytes())["coefficients"]


class WithDeadline(MID["TerminalRoute"]):
    def __init__(self):
        super().__init__()
        self.decision = None

    def act(self, view):
        if self.decision is not None and not self.decision["accepted"]:
            return MID["PlannerPolicy"].act(self, view)
        already = self.root
        action = super().act(view)
        if already is not None or self.root is None:
            return action
        r = self.root
        public = public_forecast_view(view)
        unseen = _unseen_development(public)
        x = np.array(
            [
                [
                    CAP["public_rival"](
                        public, public.players[(public.player_id + d) % 4], d, unseen
                    )[0]
                    for d in (1, 2, 3)
                ]
            ]
        )
        probabilities = curves(x, models())[0]

        # Both times include the current opportunity as time zero.
        def risk(eta):
            return float(np.interp(eta, (0, *HORIZONS), np.r_[0.0, probabilities]))

        before, after = risk(r["before"]), risk(r["after"])
        accepted = before - after >= 0.075
        self.decision = {
            "version": r["version"],
            "turn": r["turn"],
            "own": r["own"],
            "before_eta": r["before"],
            "after_eta": r["after"],
            "stock_risk": before,
            "alternative_risk": after,
            "accepted": accepted,
            "cumulative_risk": probabilities.tolist(),
            "stock": r["stock"],
            "selected": r["selected"],
        }
        if accepted:
            return action
        self.root = None
        self.pending = ()
        return next(a for a in view.legal_actions if (a.kind, a.target) == tuple(r["stock"]))


def play(slot):
    stock, _, original, (deck, dice) = MID["game"](slot, "stock")
    terminal, _, _, (deckt, rolt) = MID["game"](slot, "terminal")
    assert deck == deckt and all(a == b for a, b in zip(dice, rolt))
    if terminal["root"] is None:
        assert terminal["trace"] == stock["trace"]
        chosen = stock
        decision = None
    else:
        player = WithDeadline()
        game = MID["game"]
        with patch.dict(game.__globals__, {"actor": lambda mode: player}):
            chosen, _, moves, (deck2, roll2) = game(slot, "deadline")
        decision = player.decision
        assert decision and decision["version"] == terminal["root"]["version"]
        assert chosen["trace"] == (terminal if decision["accepted"] else stock)["trace"]
        assert deck2 == deck and all(a == b for a, b in zip(dice, roll2))
        assert [m for m in moves if m[0] < decision["version"]] == [
            m for m in original if m[0] < decision["version"]
        ]
    short = lambda e: {k: e[k] for k in ("turn", "winner", "points", "trace")}
    return {
        **slot,
        "decision": decision,
        "stock": short(stock),
        "terminal": short(terminal),
        "deadline": short(chosen),
    }


def totals(rows):
    summary = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field in ("all", r["field"])]
        w = {a: sum(r[a]["winner"] == r["seat"] for r in group) for a in ARMS}
        ds = [
            int(r["deadline"]["winner"] == r["seat"]) - int(r["stock"]["winner"] == r["seat"])
            for r in group
        ]
        strata = {}
        for r, d in zip(group, ds, strict=True):
            strata.setdefault((r["field"], r["seat"]), []).append(d)
        rng = np.random.default_rng(811294)
        boot = sum(rng.choice(d, (18000, len(d))).sum(axis=1) for d in strata.values()) / len(group)
        summary[field] = {
            "boards": len(group),
            "wins": w,
            "terminal_proposals": sum(r["decision"] is not None for r in group),
            "accepted": sum(r["decision"] is not None and r["decision"]["accepted"] for r in group),
            "traces_changed": sum(r["deadline"]["trace"] != r["stock"]["trace"] for r in group),
            "gained": ds.count(1),
            "lost": ds.count(-1),
            "ci95_pp": (100 * np.quantile(boot, [0.025, 0.975])).tolist(),
        }
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["fit", "lock", "screen", "holdout", "check"])
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    pred = HERE / "forecast.json"
    if args.mode == "fit":
        ARENA["dump"](pred, train())
        return
    lock = HERE / "freeze.json"
    identity = {
        str(f.relative_to(HERE.parents[1])): ARENA["sha"](f.read_bytes())
        for f in (
            Path(__file__),
            HERE / "PROTOCOL.md",
            pred,
            HERE.parent / "midgame/route_value.py",
            HERE.parent / "midgame/study.py",
            PREV / "forecast/capture.py",
            PREV / "forecast/score.py",
            PREV / "forecast/end-turns.jsonl.gz",
        )
    }
    identity["game_sources"] = runpy.run_path(str(HERE.parent / "provenance.py"))[
        "gameplay_digest"
    ]()
    if args.mode == "lock":
        assert not lock.exists()
        ARENA["dump"](
            lock,
            {
                "sources": identity,
                "screen": MID["lib"]["schedule"](811290, 48),
                "holdout": MID["lib"]["schedule"](811291, 64),
            },
        )
        return
    frozen = json.loads(lock.read_bytes())
    assert frozen["sources"] == identity
    if args.mode == "check":
        assert ARENA["encode"](train()) == ARENA["encode"](json.loads(pred.read_bytes()))
    modes = ["screen"] if args.mode == "check" else [args.mode]
    if args.mode == "check" and (HERE / "holdout.json").exists():
        modes.append("holdout")
    for mode in modes:
        if mode == "holdout":
            s = json.loads((HERE / "screen.json").read_bytes())["groups"]
            a = s["all"]
            assert (
                a["gained"] - a["lost"] >= 2
                and a["traces_changed"] >= 4
                and a["wins"]["deadline"] >= a["wins"]["terminal"]
                and all(s[f]["gained"] >= s[f]["lost"] for f in ("peers", "mixed"))
            )
        path = HERE / (mode + "-boards.jsonl.gz")
        slots = frozen[mode]
        if args.mode != "check":
            with (
                _single_thread_environment(),
                ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
            ):
                rows = []
                for i, row in enumerate(pool.map(play, slots), 1):
                    rows.append(row)
                    if i % 8 == 0:
                        print(mode, i, "of", len(slots), flush=True)
            path.write_bytes(
                gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0)
            )
        raw = gzip.decompress(path.read_bytes())
        rows = list(map(json.loads, raw.splitlines()))
        assert all(all(r[k] == s[k] for k in s) for r, s in zip(rows, slots, strict=True))
        result = {"journal_sha256": ARENA["sha"](raw), "groups": totals(rows)}
        if args.mode == "check":
            assert result == json.loads((HERE / (mode + ".json")).read_bytes())
        else:
            ARENA["dump"](HERE / (mode + ".json"), result)
        print(result["groups"]["all"])


if __name__ == "__main__":
    main()
