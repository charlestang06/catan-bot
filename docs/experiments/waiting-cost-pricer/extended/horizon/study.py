"""Measure the actual points projected by the waiting-cost quote on fresh action forks."""

import argparse
import importlib.util
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import numpy as np

HERE = Path(__file__).resolve().parent
POSITIONS = HERE.parent / "positions"
spec = importlib.util.spec_from_file_location("waiting_fresh_positions", POSITIONS / "study.py")
panel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(panel)
parent = panel.parent


def identity():
    return {
        str(p.relative_to(HERE.parent)): panel.sha(p.read_bytes())
        for p in (
            HERE / "study.py",
            HERE / "PROTOCOL.md",
            POSITIONS / "study.py",
            POSITIONS / "freeze.json",
        )
    }


def prefix(driver, focal, seed, purchase, target):
    seat = driver.learner
    root = driver.view
    start, initial = root.context.turn_number, root.own_victory_points
    points = []
    out = {"initial": initial, "face": None, "terminal": None}

    class AllCheckpointsReached(Exception):
        pass

    class RecordPoints(panel.matched.original_tape):
        def __init__(self, seed, driver, **kwargs):
            super().__init__(seed, driver, **kwargs)
            out["deck"] = panel.sha(panel.encode(driver.env.game.state.development_listdeck))

        def step(self, branch, view, action):
            first_draw = view.context.version == root.context.version and action.kind == parent.CARD
            if first_draw:
                before = tuple(branch.env.game.state.development_listdeck)
            result = super().step(branch, view, action)
            if first_draw:
                assert before[:-1] == tuple(branch.env.game.state.development_listdeck)
                out["face"] = before[-1]
            assert not result.truncated
            close_turn = action.kind == "END_TURN" and view.player_id == seat
            if close_turn or result.terminated:
                vp = branch.env.observe(seat).own_victory_points
                assert vp == branch.env._actual_vp()[seat]
                score = min(vp, root.rules.victory_points) - initial
                if close_turn:
                    assert view.context.turn_number == start + len(points) * 4
                    points.append(score)
                if result.terminated:
                    out["terminal"] = {"turn": view.context.turn_number, "winner": result.winner}
                    points.extend([score] * (3 - len(points)))
                if len(points) == 3:
                    out.update(points=points, rolls=self.rolls)
                    raise AllCheckpointsReached
            return result

    with patch.dict(parent.arena, {"ChanceTape": RecordPoints}):
        try:
            panel.matched.original_continuation(driver, focal, seed, purchase, target)
        except AllCheckpointsReached:
            return out
    raise RuntimeError("Missing a focal turn-end checkpoint")


def capture(assignment):
    slot, original, count = assignment
    row, saved = panel.capture(slot)
    assert panel.encode(row) == panel.encode(original)
    driver, focal = saved["state"]
    futures = []
    for i in range(count):
        seed = parent.arena["_key"](panel.DOMAIN, row["board"], row["seat"], i, 1)
        result = {"seed": seed}
        for arm, kind in zip(panel.ARMS, (parent.SETTLE, parent.CARD), strict=True):
            result[arm] = prefix(driver, focal, seed, saved[kind], row["target"])
        futures.append(result)
    return {"board": row["board"], "futures": futures}


def compare(screen, early, full):
    lookup = {r["board"]: r for r in screen}
    roots = []
    for short, long in zip(early, full, strict=True):
        original = lookup[short["board"]]
        assert long["board"] == short["board"]
        quote, actual, wins = original["price"], [], []
        for a, b in zip(short["futures"], long["futures"], strict=True):
            assert a["seed"] == b["seed"]
            assert a["card"]["face"] == b["card"]["card_drawn"]
            for arm in panel.ARMS:
                branch = a[arm]
                assert branch["deck"] == b[arm]["deck"]
                assert branch["rolls"] == b[arm]["rolls"][: len(branch["rolls"])]
                if branch["terminal"]:
                    assert branch["terminal"] == {k: b[arm][k] for k in ("turn", "winner")}
            actual.append([a[arm]["points"] for arm in panel.ARMS])
            wins.append(
                int(b["card"]["winner"] == original["seat"])
                - int(b["settlement"]["winner"] == original["seat"])
            )
        branches = np.mean(actual, axis=0)
        realized = branches[1] - branches[0]
        roots.append(
            {
                "board": short["board"],
                "site": original["target"],
                "field": original["field"],
                "buy": quote["buy_card"],
                "forecast": [quote["settle_value"], quote["card_value"]],
                "observed": branches.mean(axis=1).tolist(),
                "forecast_margin": quote["margin"],
                "realized_margin": float(realized.mean()),
                "by_turn": realized.tolist(),
                "win_change": float(np.mean(wins)),
            }
        )
    groups = {}
    for flag, label in ((True, "buy"), (False, "settle_controls")):
        rows = [r for r in roots if r["buy"] == flag]
        totals = Counter(
            r["field"] for r in screen if "price" in r and r["price"]["buy_card"] == flag
        )
        if not rows:
            groups[label] = {"roots": 0}
            continue
        groups[label] = {"roots": len(rows), "eligible": sum(totals.values())}
        metrics = (
            "forecast_settle",
            "forecast_card",
            "actual_settle",
            "actual_card",
            "forecast_margin",
            "actual_margin",
            "forecast_minus_actual_margin",
            "turn_0",
            "turn_1",
            "turn_2",
            "win_change",
        )
        estimates, samples = np.zeros(len(metrics)), np.zeros((20000, len(metrics)))
        rng = np.random.default_rng(997786117)
        for field, total in sorted(totals.items()):
            group = [r for r in rows if r["field"] == field]
            assert group
            values = np.array(
                [
                    [
                        *r["forecast"],
                        *r["observed"],
                        r["forecast_margin"],
                        r["realized_margin"],
                        r["forecast_margin"] - r["realized_margin"],
                        *r["by_turn"],
                        r["win_change"],
                    ]
                    for r in group
                ]
            )
            weight = total / sum(totals.values())
            estimates += weight * values.mean(axis=0)
            samples += weight * values[
                rng.integers(len(values), size=(len(samples), len(values)))
            ].mean(axis=1)
        low, high = np.quantile(samples, [0.025, 0.975], axis=0)
        groups[label].update(
            {
                k: {"estimate": float(v), "board_ci95": [float(a), float(b)]}
                for k, v, a, b in zip(metrics, estimates, low, high, strict=True)
            }
        )
    return {"groups": groups, "roots": roots}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "run", "score", "verify"))
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=1)
    args = parser.parse_args()
    lock = HERE / "freeze.json"
    if args.phase == "lock":
        with lock.open("x") as stream:
            stream.write(json.dumps(identity(), indent=2) + "\n")
        return
    assert json.loads(lock.read_bytes()) == identity()
    screen, screen_sha = panel.read_rows(POSITIONS / "screen.jsonl.gz")
    selected = json.loads((POSITIONS / "selection.json").read_bytes())
    assert selected == {"screen_sha256": screen_sha, "selected": panel.selection(screen)}
    slots = json.loads((POSITIONS / "freeze.json").read_bytes())["schedule"]
    indexed = {r["board"]: (s, r) for s, r in zip(slots, screen, strict=True)}
    assignments = [(*indexed[item["board"]], item["pairs"]) for item in selected["selected"]]
    journal = HERE / "checkpoints.jsonl.gz"
    if args.phase == "run":
        panel.write_rows(journal, panel.run_pool(capture, assignments, args.workers))
        return
    early, checksum = panel.read_rows(journal)
    full, full_sha = panel.read_rows(POSITIONS / "pairs.jsonl.gz")
    result = {
        "checkpoint_sha256": checksum,
        "positions_sha256": full_sha,
        **compare(screen, early, full),
    }
    if args.phase == "score":
        panel.dump(HERE / "summary.json", result)
    else:
        assert result == json.loads((HERE / "summary.json").read_bytes())
        panel._configure_worker()
        assert panel.encode(capture(assignments[0])) == panel.encode(early[0])
    print(json.dumps(result["groups"]))


if __name__ == "__main__":
    main()
