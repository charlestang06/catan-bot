"""Match a portfolio of retained hands against v8 and the earlier fixed build."""

import argparse
import json
import runpy
import sys
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from itertools import product
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.race_ssl import _per_roll
from colonist_rl.settlement_sites import settlement_exclusion, settlement_site_distances
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / "v8-strategic-continuations/discard"
old_candidate = runpy.run_path(str(OLD / "candidate.py"))
old_stub = ModuleType("candidate")
Base = old_stub.DiscardPolicy = old_candidate["DiscardPolicy"]
with patch.dict(sys.modules, {"candidate": old_stub}):
    OLD_RUN = runpy.run_path(str(OLD / "study.py"))
ARENA, PANEL = OLD_RUN["ARENA"], OLD_RUN["PANEL"]
COST = {k: np.array(v) for k, v in PUBLIC_BUILD_COSTS.items()}
RNG = np.random.default_rng(811280)
DICE = RNG.integers(1, 7, (2, 32, 7)).sum(axis=0)
STEAL = RNG.uniform(0, 1, 32)
CARD = np.array((0, 0, 1, 1, 1))


def recipes(view):
    values = []
    obj = board_production(view.board)
    sites = settlement_site_distances(
        view, view.player_id, settlement_exclusion(view.board, view.buildings)
    )
    for kind, targets in old_candidate["builds"](view).items():
        gain = 2 if kind == "BUILD_ROAD" else 1
        yield_bonus = 0 if kind == "BUILD_ROAD" else max(obj.pips[v].sum() for v in targets) / 36
        values.append(
            (kind, COST[kind], gain + yield_bonus + 5 * (view.own_victory_points + gain >= 10))
        )
    next_sites = [v for v, d in sites.items() if d == 1]
    if next_sites:
        bonus = max(obj.pips[v].sum() for v in next_sites) / 36
        values.append(
            (
                "ROAD_AND_SITE",
                COST["BUILD_ROAD"] + COST["BUILD_SETTLEMENT"],
                1 + bonus + 5 * (view.own_victory_points >= 9),
            )
        )
    played_knights = sum(p.played_knights for p in view.players)
    if sum(p.development_count for p in view.players) + played_knights < sum(
        view.rules.development_cards
    ):
        values.append(("DEVELOPMENT", CARD, 0.68))
    return values


def portfolio(view, prior):
    before = np.asarray(view.hand)
    size = sum(view.hand) - sum(view.hand) // 2
    hands = np.array([h for h in product(*(range(n + 1) for n in before)) if sum(h) == size])
    rates = np.asarray(prior["rates"])
    bank = np.array(prior["bank_before"]) + before - hands
    byroll = np.array(_per_roll(view, view.player_id))
    distance = (view.player_id - view.context.turn_owner) % 4
    yields = [byroll[DICE[:, :n] - 2].sum(axis=1) for n in (distance, distance + 4)]
    plans = recipes(view)
    scores = np.zeros(len(hands))
    for start in range(0, len(hands), 64):
        hand = hands[start : start + 64]
        after = np.broadcast_to(hand[:, None, :], (len(hand), 32, 5)).copy()
        # In half the scenarios an opposing current robber takes a uniformly chosen card.
        if distance:
            ix = np.arange(0, 32, 2)
            indices = (
                np.cumsum(hand, axis=1)[:, None, :] <= (STEAL[ix] * size)[None, :, None]
            ).sum(axis=2)
            after[np.arange(len(hand))[:, None], ix, indices] -= 1
        for weight, income in zip((0.72, 0.28), yields, strict=True):
            cash = after + income
            vals = []
            supply = np.maximum(0, bank[start : start + len(hand), None, :] - income)
            for _, cost, value in plans:
                missing = np.maximum(0, cost - cash)
                credits = (np.maximum(0, cash - cost) // rates).sum(axis=2)
                need = missing.sum(axis=2)
                unfilled = np.maximum(
                    np.maximum(0, need - credits), np.maximum(missing - supply, 0).sum(axis=2)
                )
                vals.append(value / (1 + 1.4 * unfilled) - 0.05 * (need - unfilled))
            ordered = np.sort(vals, axis=0)
            alternative = ordered[-2] if len(ordered) > 1 else 0
            scores[start : start + len(hand)] += weight * (ordered[-1] + 0.20 * alternative).mean(
                axis=1
            )
    tied = np.flatnonzero(np.isclose(scores, scores.max(), atol=1e-10, rtol=0))
    scorer = HeuristicPolicy()
    best = max(tied, key=lambda i: (scorer._utility(view, hands[i]), tuple(hands[i])))
    return [int(x) for x in hands[best]], {
        "score": float(scores[best]),
        "hands": len(hands),
        "recipes": [n for n, _, _ in plans],
    }


def alternative(view):
    goal = old_candidate["choose"](view)
    if goal is not None:
        goal["original_retained"] = goal["retained_goal"]
        goal["retained_goal"], goal["portfolio"] = portfolio(view, goal)
    return goal


class OptionalHand(Base):
    def act(self, view):
        if self.arm == "hand" and self.goal is None and view.context.kind == "DISCARD":
            with patch.dict(Base.act.__globals__, {"choose": alternative}):
                return super().act(view)
        return super().act(view)


def brief(end):
    return {k: end[k] for k in ("turn", "winner", "points", "trace")}


def fresh(slot):
    fn = OLD_RUN["one_game"]
    with patch.dict(fn.__globals__, {"DiscardPolicy": OptionalHand}):
        stock, moves, measured = fn(slot, "stock")
        if measured is None:
            return {**slot, "stock": brief(stock), "adaptive": brief(stock), "goal": None}
        new, actions, goal = fn(slot, "hand")
    assert goal["version"] == measured["version"]
    assert new["deck"] == stock["deck"] and all(
        x == y for x, y in zip(new["rolls"], stock["rolls"])
    )
    assert [m for m in moves if m[0] < goal["version"]] == [
        m for m in actions if m[0] < goal["version"]
    ]
    return {
        **slot,
        "stock": brief(stock),
        "adaptive": brief(new),
        "goal": goal,
        "stock_kept": measured["retained_actual"],
    }


def branches(row):
    slot = {k: row[k] for k in ("board", "layout", "seat", "chance", "field")}
    goal = row["arms"]["stock"]["goal"]
    driver, focal = OLD_RUN["root_state"](slot, goal["version"])
    adapted = OptionalHand("hand")
    adapted.__dict__.update(deepcopy(focal.__dict__))
    # A new fork tape reshuffles the *remaining* deck. Reproduce the archived tape
    # from setup so an already drawn deck truly keeps its original order.
    historic = {}
    one = OLD_RUN["one_game"]
    for name in ("stock", "follow", "adaptive"):
        with patch.dict(one.__globals__, {"DiscardPolicy": OptionalHand}):
            end, _, g = one(slot, "hand" if name == "adaptive" else name)
        if name != "adaptive":
            assert end["trace"] == row["arms"][name]["trace"]
        historic[name] = {
            "winner": end["winner"],
            "points": end["points"],
            "kept": g["retained_actual"],
            "completed": g["completed"],
        }
    out = [{"chance": slot["chance"], "arms": historic}]
    for i in range(4):
        seed = ARENA["_key"](811282, slot["board"], i)
        arms = {}
        reference = None
        for name in ("stock", "follow", "adaptive"):
            actor = adapted if name == "adaptive" else focal
            end = OLD_RUN["future"]((driver, actor), "hand" if name == "adaptive" else name, seed)
            if reference is None:
                reference = end
            assert reference["deck"] == end["deck"] and all(
                a == b for a, b in zip(reference["rolls"], end["rolls"])
            )
            g = end["goal"]
            arms[name] = {
                "winner": end["winner"],
                "points": end["points"],
                "kept": g["retained_actual"],
                "completed": g["completed"],
            }
        out.append({"chance": seed, "arms": arms})
    return {**slot, "target": [goal["kind"], goal["target"]], "futures": out}


def fresh_score(rows):
    output = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field in ("all", r["field"])]
        old = np.array([r["stock"]["winner"] == r["seat"] for r in group], dtype=int)
        new = np.array([r["adaptive"]["winner"] == r["seat"] for r in group], dtype=int)
        delta = new - old
        parts = {}
        for r, d in zip(group, delta, strict=True):
            parts.setdefault((r["field"], r["seat"]), []).append(d)
        rng = np.random.default_rng(811281)
        sample = sum(rng.choice(ds, (12000, len(ds))).sum(axis=1) for ds in parts.values()) / len(
            group
        )
        output[field] = {
            "boards": len(group),
            "wins": [int(old.sum()), int(new.sum())],
            "gain": int(sum(delta > 0)),
            "loss": int(sum(delta < 0)),
            "ci95_pp": (100 * np.quantile(sample, [0.025, 0.975])).tolist(),
            "roots": sum(r["goal"] is not None for r in group),
            "traces_changed": sum(r["stock"]["trace"] != r["adaptive"]["trace"] for r in group),
            "hands_changed": sum(
                r["goal"] is not None and r["stock_kept"] != r["goal"]["retained_actual"]
                for r in group
            ),
        }
    return output


def summary(rows, mode):
    if mode != "fork":
        return fresh_score(rows)
    result = {}
    for name, indices in (("archive", [0]), ("new_futures", range(1, 5))):
        score = {}
        for arm in ("stock", "follow", "adaptive"):
            ds = np.array(
                [
                    [
                        int(r["futures"][i]["arms"][arm]["winner"] == r["seat"])
                        - int(r["futures"][i]["arms"]["stock"]["winner"] == r["seat"])
                        for i in indices
                    ]
                    for r in rows
                ]
            )
            cluster = ds.mean(axis=1)
            boot = np.random.default_rng(811282).choice(cluster, (16000, len(rows))).mean(axis=1)
            score[arm] = {
                "wins": sum(
                    r["futures"][i]["arms"][arm]["winner"] == r["seat"]
                    for r in rows
                    for i in indices
                ),
                "target": sum(
                    r["futures"][i]["arms"][arm]["completed"] for r in rows for i in indices
                ),
                "gain": int((ds > 0).sum()),
                "loss": int((ds < 0).sum()),
                "vs_stock_root_ci95_pp": (100 * np.quantile(boot, [0.025, 0.975])).tolist(),
            }
        result[name] = score
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["freeze", "screen", "confirm", "fork", "check"])
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    path = HERE / "freeze.json"
    sources = {
        p.name: ARENA["sha"](p.read_bytes())
        for p in (Path(__file__), HERE / "PROTOCOL.md", OLD / "candidate.py", OLD / "study.py")
    }
    sources["game_sources"] = runpy.run_path(str(HERE.parent / "provenance.py"))[
        "gameplay_digest"
    ]()
    sources["old_screen"] = ARENA["sha"]((OLD / "screen-games.jsonl.gz").read_bytes())
    if args.mode == "freeze":
        assert not path.exists()
        ARENA["dump"](
            path,
            {
                "sources": sources,
                "screen": PANEL["schedule"](811280, 64),
                "confirm": PANEL["schedule"](811281, 96),
            },
        )
        return
    locked = json.loads(path.read_bytes())
    assert locked["sources"] == sources
    roots = [
        r
        for r in OLD_RUN["read_journal"](OLD / "screen-games.jsonl.gz")[0]
        if r["arms"]["stock"]["goal"]
    ]
    assert len(roots) == 16
    modes = ["screen", "fork"] if args.mode == "check" else [args.mode]
    if args.mode == "check" and (HERE / "confirm.json").exists():
        modes.append("confirm")
    for mode in modes:
        if mode == "confirm":
            s = json.loads((HERE / "screen.json").read_bytes())["groups"]
            assert (
                s["all"]["gain"] - s["all"]["loss"] >= 2
                and s["all"]["traces_changed"] >= 4
                and all(s[f]["gain"] >= s[f]["loss"] for f in ("peers", "mixed"))
            )
        slots = roots if mode == "fork" else locked[mode]
        journal = HERE / (mode + "-boards.jsonl.gz")
        if args.mode != "check":
            func = branches if mode == "fork" else fresh
            with (
                _single_thread_environment(),
                ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
            ):
                rows = []
                for i, r in enumerate(pool.map(func, slots), 1):
                    rows.append(r)
                    if i % 8 == 0:
                        print(mode, i, "of", len(slots), flush=True)
            OLD_RUN["write_journal"](journal, rows)
        rows, digest = OLD_RUN["read_journal"](journal)
        assert all(
            all(r[k] == s[k] for k in ("board", "chance", "layout", "field", "seat"))
            for r, s in zip(rows, slots, strict=True)
        )
        result = {"journal_sha256": digest, "groups": summary(rows, mode)}
        output = HERE / (mode + ".json")
        if args.mode == "check":
            assert result == json.loads(output.read_bytes())
        else:
            ARENA["dump"](output, result)
        print(mode, result, flush=True)


if __name__ == "__main__":
    main()
