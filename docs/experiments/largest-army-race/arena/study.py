"""Evaluate the locked Largest Army candidate on complete paired games."""

import argparse
import gzip
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import cache, partial
from math import comb
from pathlib import Path
from statistics import mean

import baseline as base

from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = base.HERE
CANDIDATE = HERE.parent / "candidate.py"
ARMS = ("stock", "priced", "army")
PAIRS = (("army", "stock"), ("army", "priced"), ("priced", "stock"))


@cache
def candidate():
    return base.load("tested_army_race", CANDIDATE).ArmyRacePlanner


def identity():
    positions = HERE.parent / "positions/freeze.json"
    fresh = json.loads((HERE / "schedule.json").read_bytes())["schedule"]
    other = json.loads(positions.read_bytes())["schedule"]
    assert len({r["layout"] for r in (*fresh, *other)}) == len(fresh) + len(other)
    return {
        "schedule_sha256": base.sha((HERE / "schedule.json").read_bytes()),
        "disjoint_position_schedule_sha256": base.sha(positions.read_bytes()),
        "candidate_and_local_imports": base.old.runtime_files([CANDIDATE]),
        "runner_sha256": base.sha(Path(__file__).read_bytes()),
    }


def candidate_game(slot, cache_dir):
    played = base.play(slot, candidate()())
    output = {"slot": slot, "army": played}
    dest = cache_dir / f"{slot['board']}-army.json.gz"
    temp = dest.with_suffix(".tmp")
    temp.write_bytes(gzip.compress(base.encode(output), compresslevel=2, mtime=0))
    temp.replace(dest)
    return slot["board"]


def race(game, events, slot, decision):
    version, start = decision["version"], decision["turn"]
    seat, site = slot["seat"], decision["stock"]["target"]
    played = [0] * 4
    city, acquired = None, None
    for ver, turn, player, kind, action in events:
        if kind != "act":
            continue
        if ver < version:
            if action["kind"] == "PLAY_KNIGHT_CARD":
                played[player] += 1
        elif player == seat:
            if action["kind"] == "BUILD_CITY" and city is None:
                city = turn
            if (
                action["kind"] == "BUILD_SETTLEMENT"
                and action["target"] == site
                and acquired is None
            ):
                acquired = turn
    before = [x for x in game["army_transfers"] if x[0] < version]
    after = [x for x in game["army_transfers"] if x[0] >= version]
    claims = [t for _, t, who, _ in after if who == seat]
    draw = [face for v, _, face in game["focal_draws"] if v == version]
    assert len(draw) <= 1
    return {
        "knights_played_at_choice": played,
        "army_holder_at_choice": before[-1][2] if before else None,
        "purchased_face": draw[0] if draw else None,
        "focal_next_army_claim": claims[0] if claims else None,
        "focal_holds_army_at_end": bool(
            game["army_transfers"] and game["army_transfers"][-1][2] == seat
        ),
        "focal_next_city": city,
        "first_build_of_target": acquired,
        "site_fate": base.old.previous.site_fate(events, slot, decision)
        if draw
        else {"status": "exact_focal", "turn": start, "elapsed_table_turns": 0},
    }


def assemble(slot, games):
    stock, events, _ = games["stock"]
    pr, contender = (games[a][2] for a in ("priced", "army"))
    assert bool(pr) == bool(contender)
    if pr:
        assert all(pr[k] == contender[k] for k in ("version", "turn", "stock", "hand"))
    out = {**slot, "decisions": {"priced": pr, "army": contender}, "race": {}}
    for name in ARMS:
        result, actions, decision = games[name]
        if name != "stock":
            base.old.validate_intervention(events, actions, decision)
        assert result["deck"] == stock["deck"] and all(
            x == y for x, y in zip(stock["rolls"], result["rolls"])
        )
        assert base.sha(base.encode(actions)) == result["trace"]
        if not base.old.buys_card(decision):
            assert base.encode(result) == base.encode(stock)
        if pr:
            out["race"][name] = race(result, actions, slot, pr)
        out[name] = result
    if base.old.buys_card(pr) == base.old.buys_card(contender):
        assert base.encode(out["priced"]) == base.encode(out["army"])
    return out


def from_cache(slot, work_dir):
    cached = base.read_base(work_dir, slot)
    other = json.loads(gzip.decompress((work_dir / f"{slot['board']}-army.json.gz").read_bytes()))
    assert other["slot"] == slot
    return assemble(slot, {**cached, **other})


def verify(rows, schedule):
    assert len(rows) == len(schedule) == base.COUNT
    assert len({r["layout"] for r in rows}) == len(rows)
    assert set(Counter((r["field"], r["seat"]) for r in rows).values()) == {len(rows) // 8}
    for r, slot in zip(rows, schedule, strict=True):
        assert all(r[k] == v for k, v in slot.items())
        selected = r["decisions"]
        assert bool(selected["army"]) == bool(selected["priced"]) == bool(r["race"])
        for arm in ARMS:
            game, stock = r[arm], r["stock"]
            assert game["winner"] in range(4) and game["points"][game["winner"]] >= 10
            assert game["deck"] == stock["deck"] and all(
                x == y for x, y in zip(stock["rolls"], game["rolls"])
            )
            buy = base.old.buys_card(selected.get(arm))
            if not buy:
                assert game == stock
            if r["race"]:
                data = r["race"][arm]
                assert buy == bool(data["purchased_face"])
                assert (
                    data["knights_played_at_choice"]
                    == r["race"]["stock"]["knights_played_at_choice"]
                )
                assert data["army_holder_at_choice"] == r["race"]["stock"]["army_holder_at_choice"]
                fate = data["site_fate"]
                assert (data["first_build_of_target"] is not None) == (
                    fate["status"] == "exact_focal"
                )
                if fate["status"] == "exact_focal":
                    assert data["first_build_of_target"] == fate["turn"]
            if arm != "stock":
                assert buy == (game["trace"] != stock["trace"])
        if base.old.buys_card(selected["army"]) == base.old.buys_card(selected["priced"]):
            assert r["army"] == r["priced"]


def sign_test(gains, losses):
    n = gains + losses
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(gains, losses) + 1)) / 2**n)


def panel(rows):
    comparisons = {}
    for new, ref in PAIRS:
        paired = base.old.previous.paired_delta(rows, new, ref, base.DOMAIN)
        paired["exact_p_two_sided"] = sign_test(len(paired["gained"]), len(paired["lost"]))
        comparisons[f"{new}_vs_{ref}"] = paired
    races = [r for r in rows if r["race"]]
    return {
        "boards": len(rows),
        "eligible": len(races),
        "wins": {a: sum(r[a]["winner"] == r["seat"] for r in rows) for a in ARMS},
        "mean_capped_vp": {a: mean(min(10, r[a]["points"][r["seat"]]) for r in rows) for a in ARMS},
        "buys": {
            a: sum(base.old.buys_card(r["decisions"][a]) for r in races) for a in ("priced", "army")
        },
        "eligible_focal_army_claims_after_choice": {
            a: sum(r["race"][a]["focal_next_army_claim"] is not None for r in races) for a in ARMS
        },
        "eligible_focal_holds_army_at_end": {
            a: sum(r["race"][a]["focal_holds_army_at_end"] for r in races) for a in ARMS
        },
        "eligible_focal_built_a_city_after_choice": {
            a: sum(r["race"][a]["focal_next_city"] is not None for r in races) for a in ARMS
        },
        "eligible_focal_ever_built_target": {
            a: sum(r["race"][a]["first_build_of_target"] is not None for r in races) for a in ARMS
        },
        "paired": comparisons,
    }


def report(rows):
    panels = {
        name: panel([r for r in rows if name in ("all", r["field"])])
        for name in ("all", *base.arena.FIELDS)
    }
    paired = panels["all"]["paired"]
    primary = paired["army_vs_stock"]
    gates = {
        "gain_at_least_two_pp": primary["delta_pp"] >= 2.0,
        "positive_paired_lower_95": primary["ci95_pp"][0] > 0,
        "both_fields_nondecreasing": all(
            panels[f]["paired"]["army_vs_stock"]["delta_pp"] >= 0 for f in base.arena.FIELDS
        ),
        "at_least_pricer": paired["army_vs_priced"]["delta_pp"] >= 0,
    }
    examples = {
        name: vals[0]
        for name, vals in (
            ("gain", primary["gained"]),
            ("loss", primary["lost"]),
            ("vs_pricer_gain", paired["army_vs_priced"]["gained"]),
            ("vs_pricer_loss", paired["army_vs_priced"]["lost"]),
            ("card", [r["board"] for r in rows if base.old.buys_card(r["decisions"]["army"])]),
            (
                "pricer_disagreement",
                [r["board"] for r in rows if r["army"]["trace"] != r["priced"]["trace"]],
            ),
        )
        if vals
    }
    return {"panels": panels, "gates": gates, "passed": all(gates.values()), "examples": examples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("lock", "collect", "finalize", "score", "replay"))
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=3)
    args = parser.parse_args()
    slots = base.schedule()
    lock_path = HERE / "freeze.json"
    locked = identity()
    if args.mode == "lock":
        if lock_path.exists():
            raise FileExistsError(lock_path)
        candidate()()
        return base.dump(lock_path, locked)
    assert json.loads(lock_path.read_bytes()) == locked
    if args.mode in ("collect", "finalize") and args.work_dir is None:
        parser.error("a scratch --work-dir is required")
    if args.mode == "collect":
        args.work_dir.mkdir(exist_ok=True, parents=True)
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            for i, _ in enumerate(
                pool.map(partial(candidate_game, cache_dir=args.work_dir), slots), 1
            ):
                if i % 16 == 0:
                    print("Completed candidate", i, "of", len(slots), flush=True)
        return
    archive, result = HERE / "games.jsonl.gz", HERE / "summary.json"
    if args.mode == "finalize":
        rows = [from_cache(s, args.work_dir) for s in slots]
        verify(rows, slots)
        raw = b"".join(base.encode(r) + b"\n" for r in rows)
        archive.write_bytes(gzip.compress(raw, mtime=0))
    else:
        raw = gzip.decompress(archive.read_bytes())
        rows = list(map(json.loads, raw.splitlines()))
        verify(rows, slots)
    data = {
        "freeze_sha256": base.sha(lock_path.read_bytes()),
        "journal_sha256": base.sha(raw),
        **report(rows),
    }
    if args.mode == "finalize":
        base.dump(result, data)
    else:
        assert json.loads(result.read_bytes()) == data
    if args.mode == "replay":
        _configure_worker()
        boards = {slots[0]["board"], slots[1]["board"], *data["examples"].values()}
        for s, row in zip(slots, rows, strict=True):
            if s["board"] in boards:
                rec = assemble(
                    s,
                    {
                        "stock": base.play(s),
                        "priced": base.play(s, base.PlannerPolicy(waiting_cost=True)),
                        "army": base.play(s, candidate()()),
                    },
                )
                assert base.encode(rec) == base.encode(row)
        print("Replayed three arms on", sorted(boards), flush=True)
    print(json.dumps({"wins": data["panels"]["all"]["wins"], "gates": data["gates"]}), flush=True)


if __name__ == "__main__":
    main()
