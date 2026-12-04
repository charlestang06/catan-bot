"""Continuations and public-only plan choices from actual Army acquisitions."""

import argparse
import gzip
import importlib.util
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from functools import cache
from pathlib import Path

import numpy as np
import plans
import roots

from colonist_rl.adapters.observation_io import view_from_dict
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE, STUDIES = roots.HERE, roots.STUDIES
K = roots.ARENA["_key"]
HISTORICAL = 998614025
WORLDS = 6


@cache
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def history():
    old = load("post_award_original_screen", STUDIES / "largest-army-race/positions/screen.py")
    schedule = json.loads((old.HERE / "freeze.json").read_bytes())["schedule"]
    slot = next(s for s in schedule if s["board"] == HISTORICAL)
    r, saved = old.capture(slot)
    original = next(s for s in roots.data(old.HERE / "screen.jsonl.gz") if s["board"] == HISTORICAL)
    assert roots.encode(r) == roots.encode(original) and r["target"] == 39
    dr, actor = deepcopy(saved["state"])
    seed = K(old.DOMAIN, HISTORICAL, slot["seat"], 10, 1)
    tape = roots.ARENA["ChanceTape"](seed, dr, reuse_observations=True)
    prior = roots.data(STUDIES / "largest-army-race/depth/extra.jsonl.gz")
    ref = next(
        f["card"]
        for p in prior
        if p["board"] == HISTORICAL
        for f in p["futures"]
        if f["seed"] == seed
    )
    assert roots.sha(roots.encode(dr.env.game.state.development_listdeck)) == ref["deck"]
    award = None
    post_claim_purchases = []
    for i in range(5000):
        v = roots.BASE["offer"](dr, actor) if i else dr.view
        if award:
            root = roots.position(dr, actor, award, r["target"])
            if root:
                assert award["previous"] == 2 and root["targets"]["city"] == 39
                assert (66, plans.SETTLE, 39) in post_claim_purchases
                return (
                    {
                        **slot,
                        **root,
                        "historical": True,
                        "purchases_after_award_before_menu": post_claim_purchases,
                    },
                    (dr, actor),
                    tape,
                    ref,
                )
        move = (
            next(a for a in v.legal_actions if a == saved[old.parent.CARD])
            if not i
            else actor.act(v)
            if v.player_id == dr.learner
            else dr.opponent_action()
        )
        if award and v.player_id == dr.learner and move.kind in plans.SPENDS:
            post_claim_purchases.append((v.context.turn_number, move.kind, move.target))
        result = tape.step(dr, v, move)
        if (
            move.kind == "PLAY_KNIGHT_CARD"
            and v.player_id == dr.learner
            and roots.holder(v) != dr.learner
            and roots.holder(result.observation) == dr.learner
        ):
            award = {
                "turn": v.context.turn_number,
                "previous": roots.holder(v),
                "scores_before": [p.victory_points for p in v.players],
                "version": v.context.version,
            }
        assert not result.terminated and not result.truncated
    raise RuntimeError("Historical post-award opportunity not reached")


def play(dr, actor, tape, root, which):
    me = dr.learner
    start = root["turn"]
    plan = plans.BuildPlan(which, root["targets"], start)
    deck = roots.sha(roots.encode(dr.env.game.state.development_listdeck))
    awards, spending = [], []
    for i in range(5000):
        v = roots.BASE["offer"](dr, actor) if i else dr.view
        t = v.context.turn_number
        if v.player_id == me:
            stock = actor.act(v)
            a = plan.act(actor, v, stock)
            if a.kind in plans.SPENDS and a.kind != "END_TURN" or a != stock:
                record = {"turn": t, "kind": a.kind, "target": a.target}
                if a.kind == "MARITIME_TRADE":
                    record.update(give=a.give, receive=a.receive)
                if a != stock:
                    record["stock"] = [stock.kind, stock.target]
                spending.append(record)
        else:
            a = dr.opponent_action()
        assert any(a is legal for legal in v.legal_actions)
        result = tape.step(dr, v, a)
        if a.kind == "PLAY_KNIGHT_CARD" and roots.holder(v) != roots.holder(result.observation):
            awards.append([t, roots.holder(v), roots.holder(result.observation)])
        if result.terminated or result.truncated:
            terminal = roots.BASE["terminal"](dr, result)
            return {
                **terminal,
                "turn": t,
                "deck": deck,
                "rolls": tape.rolls,
                "spending": spending,
                "army_transfers": awards,
                "terminal_holder": roots.holder(result.observation),
            }
    raise ValueError("Post-award continuation did not resolve")


def matched(out):
    ref = out["stock"]
    for k in ("city", "site"):
        branch = out[k]
        assert branch["deck"] == ref["deck"] and all(
            a == b for a, b in zip(branch["rolls"], ref["rolls"])
        )
        if not any("stock" in x for x in branch["spending"]):
            assert branch == ref


def choice(root):
    policy = load("post_award_public_worlds", HERE.parent / "candidate.py")
    v = view_from_dict(root["observation"])
    assert [p.player_id for p in v.players] == list(range(4))
    rows = []
    for i in range(WORLDS):
        seed = K(998738, v.player_id, v.context.version, root["targets"]["site"], i)
        try:
            world = policy.public_world(v, seed)
        except ValueError as exc:
            return {"plan": "stock", "fallback": str(exc), "worlds": rows}
        if world is None:
            return {"plan": "stock", "fallback": "no feasible public world", "worlds": rows}
        dr, actor, tape = world
        assert dr.view.player_id == v.player_id and set(dr.view.legal_actions) == set(
            v.legal_actions
        )
        out = {}
        for kind in plans.PLANS:
            d, a, tt = deepcopy((dr, actor, tape))
            out[kind] = play(d, a, tt, root, kind)
        matched(out)
        rows.append(
            {
                "seed": seed,
                "winners": {k: g["winner"] for k, g in out.items()},
                "end_turns": {k: g["turn"] for k, g in out.items()},
            }
        )
    wins = {k: sum(w["winners"][k] == v.player_id for w in rows) for k in plans.PLANS}
    best = max(("city", "site"), key=lambda k: wins[k])
    return {
        "plan": best if wins[best] >= wins["stock"] + 2 else "stock",
        "wins": wins,
        "worlds": rows,
    }


def recover(task):
    slot, root = task
    if slot is None:
        observed, state, _, _ = history()
    else:
        observed, state = roots.capture(slot)
    assert roots.encode(observed) == roots.encode(root)
    return state


def trials(task):
    _, root = task
    state = recover(task)
    out = []
    for i in range(24 if root.get("historical") else 12):
        seed = K(998737, root["board"], root["seat"], i)
        arms = {}
        for name in plans.PLANS:
            d, a = deepcopy(state)
            tape = roots.ARENA["ChanceTape"](seed, d, reuse_observations=True)
            arms[name] = play(d, a, tape, root, name)
        matched(arms)
        out.append({"seed": seed, **arms})
    return {
        "board": root["board"],
        "seat": root["seat"],
        "historical": bool(root.get("historical")),
        "futures": out,
    }


def public(task):
    _, r = task
    return {"board": r["board"], "quote": choice(r)}


def tasks():
    sched = json.loads((HERE / "schedule.json").read_bytes())["schedule"]
    rows = roots.data(HERE / "screen.jsonl.gz")
    sample = json.loads((HERE / "selection.json").read_bytes())
    assert roots.select(rows) == sample["boards"]
    items = [(s, r) for s, r in zip(sched, rows, strict=True) if s["board"] in sample["boards"]]
    old, state, tape, ref = history()
    actual = play(*state, tape, old, "stock")
    assert (
        actual["winner"] == ref["winner"]
        and actual["points"] == ref["points"]
        and actual["rolls"] == [tuple(z) for z in ref["rolls"]]
    )
    return [*items, (None, old)]


def measures(g, r):
    me, start = r["seat"], r["turn"]
    past = r["award"]["previous"]
    # When Army was unclaimed, classify the strongest rival(s) by public score at the root.
    scores = r["public_points"]
    best = max(x for i, x in enumerate(scores) if i != me)
    leaders = [i for i, x in enumerate(scores) if i != me and x == best]
    early = [x for x in g["spending"] if x["turn"] <= start + 16]
    return {
        "wins": g["winner"] == me,
        "former_holder_wins": g["winner"] == past,
        "other_rival_wins": g["winner"] not in (me, past),
        "leading_rival_wins": g["winner"] in leaders,
        "held_at_end": g["terminal_holder"] == me,
        "rival_finish_by_four": g["winner"] != me and g["turn"] <= start + 16,
        "city_by_four": any(x["kind"] == plans.CITY for x in early),
        "named_city_by_four": any(
            x["kind"] == plans.CITY and x["target"] == r["targets"]["city"] for x in early
        ),
        "named_site_by_four": any(
            x["kind"] == plans.SETTLE and x["target"] == r["targets"]["site"] for x in early
        ),
    }


def describe(group):
    if not group:
        return {"roots": 0}
    out = {}
    rng = np.random.default_rng(998735903)
    for name in (*plans.PLANS, "public_choice"):
        effects = []
        totals = {}
        for r, p, quote in group:
            arm = quote["plan"] if name == "public_choice" else name
            diff = []
            for f in p["futures"]:
                m = measures(f[arm], r)
                for k, v in m.items():
                    totals[k] = totals.get(k, 0) + int(v)
                diff.append(int(m["wins"]) - int(measures(f["stock"], r)["wins"]))
            effects.append(np.asarray(diff))
        means = np.array([a.mean() for a in effects])
        between = rng.choice(means, (20000, len(effects))).mean(axis=1)
        within = sum(rng.choice(a, (20000, len(a))).mean(axis=1) for a in effects) / len(effects)
        out[name] = {
            **totals,
            "gain_pp": 100 * float(means.mean()),
            "board_ci95_pp": (100 * np.quantile(between, [0.025, 0.975])).tolist(),
            "fixed_root_ci95_pp": (100 * np.quantile(within, [0.025, 0.975])).tolist(),
        }
    return {
        "roots": len(group),
        "futures": sum(len(p["futures"]) for _, p, _ in group),
        "plans": out,
    }


def bindings():
    paths = [
        Path(__file__),
        HERE / "plans.py",
        HERE / "SELECTION.md",
        HERE / "schedule.json",
        HERE.parent / "candidate.py",
        HERE.parent / "candidate-lock.json",
        STUDIES / "largest-army-race/positions/screen.jsonl.gz",
        STUDIES / "largest-army-race/depth/extra.jsonl.gz",
    ]
    paths.extend(sorted((HERE.parent).glob("world*.py")))
    return {str(p.relative_to(STUDIES)): roots.sha(p.read_bytes()) for p in paths}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("lock", "native", "public", "score", "verify"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    lock = HERE / "fork-lock.json"
    if args.phase == "lock":
        assert not lock.exists()
        roots.dump(lock, bindings())
        return
    assert json.loads(lock.read_bytes()) == bindings()
    work = tasks()
    if args.phase in ("native", "public"):
        fn = trials if args.phase == "native" else public
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for row in pool.map(fn, work):
                rows.append(row)
                if len(rows) % 3 == 0:
                    print(args.phase, len(rows), "of", len(work), flush=True)
        roots.save(HERE / f"{args.phase}.jsonl.gz", rows)
        return
    native = roots.data(HERE / "native.jsonl.gz")
    public_rows = roots.data(HERE / "public.jsonl.gz")
    group = []
    for (_, r), n, q in zip(work, native, public_rows, strict=True):
        assert n["board"] == q["board"] == r["board"]
        assert len({f["seed"] for f in n["futures"]}) == len(n["futures"])
        for f in n["futures"]:
            matched({k: f[k] for k in plans.PLANS})
            assert all(f[k]["points"][f[k]["winner"]] >= 10 for k in plans.PLANS)
        group.append((r, n, q["quote"]))
    fresh = [g for g in group if not g[1]["historical"]]
    out = {
        "all_fresh": describe(fresh),
        "fresh_initial": describe([g for g in fresh if g[0]["award"]["previous"] is None]),
        "fresh_takeovers": describe([g for g in fresh if g[0]["award"]["previous"] is not None]),
        "historical": describe([group[-1]]),
        "choices": [
            {
                "board": r["board"],
                "seat": r["seat"],
                "turn": r["turn"],
                "holder_lost": r["award"]["previous"],
                "targets": r["targets"],
                "plan": q["plan"],
                "fallback": q.get("fallback"),
                "by_root": describe([(r, n, q)]),
            }
            for r, n, q in group
        ],
        "hashes": {
            a: roots.sha(gzip.decompress((HERE / f"{a}.jsonl.gz").read_bytes()))
            for a in ("native", "public")
        },
    }
    stats = HERE / "summary.json"
    if args.phase == "score":
        roots.dump(stats, out)
    else:
        assert json.loads(stats.read_bytes()) == out
        for task, n in ((work[0], native[0]), (work[-1], native[-1])):
            _, r = task
            state = recover(task)
            seed = n["futures"][0]["seed"]
            for k in plans.PLANS:
                d, a = deepcopy(state)
                t = roots.ARENA["ChanceTape"](seed, d, reuse_observations=True)
                assert roots.encode(play(d, a, t, r, k)) == roots.encode(n["futures"][0][k])
    print(
        "fresh roots",
        len(fresh),
        {k: x["wins"] for k, x in out["all_fresh"].get("plans", {}).items()},
        flush=True,
    )


if __name__ == "__main__":
    main()
