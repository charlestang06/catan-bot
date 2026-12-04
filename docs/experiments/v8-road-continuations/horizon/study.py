"""Test award-road lookahead across paired continuations of recorded root positions."""

import argparse
import gzip
import json
import runpy
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

import numpy as np

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
PRIOR = EXP / "v8-tactical-decisions/roads"
ARENA = runpy.run_path(str(EXP / "v8-expansion-choice/arena.py"))
encode, sha, dump = (ARENA[k] for k in ("encode", "sha", "dump"))
SOURCES = [PRIOR / f"funding-{stage}-games.jsonl.gz" for stage in ("shared", "independent")]
ARMS = ("stock", "roads")
HORIZONS = (1, 3, 5)
FUTURES = range(1, 5)
JOURNAL = HERE / "positions.jsonl.gz"
LOCK = HERE / "freeze.json"


def originals():
    return [
        r
        for path in SOURCES
        for r in map(json.loads, gzip.decompress(path.read_bytes()).splitlines())
        if r["root"]
    ]


def manifest(rows):
    identity = runpy.run_path(str(EXP / "v8-routes-to-ten/provenance.py"))["gameplay_digest"]()
    return {
        "gameplay": identity,
        "game_version": "262e7104",
        "sources": {
            p.name: sha(p.read_bytes())
            for p in (
                *SOURCES,
                Path(__file__),
                HERE / "PROTOCOL.md",
                EXP / "v8-expansion-choice/arena.py",
            )
        },
        "positions": [
            [r["board"], r["root"]["version"], r["root"]["stock"], r["actual_edge"], r["target"]]
            for r in rows
        ],
        "futures": [[ARENA["_key"](811354, r["board"], i) for i in FUTURES] for r in rows],
    }


def menu(driver, focal, history):
    before = driver.view
    driver.maybe_offer(focal_policy=focal)
    v = driver.view
    if before.context.version != v.context.version:
        offer = v.context.offer
        assert (
            ARENA["validate_trade_offer"](offer, before, before.context)
            and v.player_id == offer.recipient
        )
        history.append(
            [
                before.context.version,
                before.context.turn_number,
                offer.proposer,
                "offer",
                asdict(offer),
            ]
        )
    return v


def step(driver, tape, view, action, history):
    assert any(a is action for a in view.legal_actions)
    history.append(
        [view.context.version, view.context.turn_number, view.player_id, "act", asdict(action)]
    )
    return tape.step(driver, view, action)


def capture(row):
    board, seat, chance = (row[k] for k in ("board", "seat", "chance"))
    d = ARENA["new_match"](board, seat, "heuristics")
    assert ARENA["layout"](d.view.board) == row["layout"] and d.planner_trade_timing == "single"
    roles = ["v8"] * 3 if row["field"] == "peers" else ["v8", "ore_wheat_sheep", "port"]
    shift = (board + seat) % 3
    for i, role in enumerate(roles[shift:] + roles[:shift], 1):
        d.policies[(seat + i) % 4] = (
            PlannerPolicy() if role == "v8" else ARENA["Specialist"](role, chance)
        )
    focal = PlannerPolicy()
    tape = ARENA["ChanceTape"](chance, d, reuse_observations=True)
    assert sha(encode(d.env.game.state.development_listdeck)) == row["deck"]
    events = []
    while d.view.context.version <= row["root"]["version"]:
        v = menu(d, focal, events)
        action = focal.act(v) if v.player_id == seat else d.opponent_action()
        if v.context.version == row["root"]["version"]:
            assert (v.context.turn_number, v.player_id, action.kind, action.target) == (
                row["root"]["turn"],
                seat,
                "BUILD_ROAD",
                row["root"]["stock"],
            )
            return (d, focal, tape), events
        assert not step(d, tape, v, action, events).terminated
    raise ValueError("Original decision missing")


def branch(snapshot, prefix, row, edge, seed):
    d, focal, tape = deepcopy(snapshot)
    if seed is not None:
        tape.seed = seed
    deck = sha(encode(d.env.game.state.development_listdeck))
    events = prefix.copy()
    seat, start, named = row["seat"], row["root"]["turn"], row["target"]
    lost = reclaimed = settled = False
    checks = {}
    for i in range(5000):
        if i:
            v = menu(d, focal, events)
            action = focal.act(v) if v.player_id == seat else d.opponent_action()
        else:
            v = d.view
            action = next(a for a in v.legal_actions if a.kind == "BUILD_ROAD" and a.target == edge)
        end = step(d, tape, v, action, events)
        assert not end.truncated
        after = end.observation
        holds = after.players[seat].has_longest_road
        if not i:
            assert holds and d.env._actual_vp()[seat] == row["root"]["own"] + 2
            assert after.players[seat].longest_road == row["root"]["length"]
        reclaimed |= lost and holds
        lost |= not holds
        settled |= (v.player_id, action.kind, action.target) == (seat, "BUILD_SETTLEMENT", named)
        due = [
            str(h)
            for h in HORIZONS
            if str(h) not in checks
            and (end.terminated or after.context.turn_number >= start + 4 * h)
        ]
        if due:
            visible = [p.victory_points for p in after.players]
            lead = visible[seat] - max(vp for p, vp in enumerate(visible) if p != seat)
            if end.terminated:
                lead = 10 if end.winner == seat else -10
            mark = {
                "held": holds,
                "reclaimed": reclaimed,
                "site": settled,
                "lead": lead,
                "finished": end.terminated,
            }
            for h in due:
                checks[h] = mark
        if end.terminated:
            points = list(d.env._actual_vp())
            assert points[end.winner] >= 10
            native = {
                "winner": end.winner,
                "points": points,
                "turn": v.context.turn_number,
                "trace": sha(encode(events)),
            }
            return (
                {
                    **native,
                    "held": holds,
                    "site": settled,
                    "reclaimed": reclaimed,
                    "checkpoints": checks,
                },
                tape.rolls,
                deck,
            )
    raise ValueError("Unfinished continuation")


def collect(row):
    snap, prefix = capture(row)
    edges = {"stock": row["root"]["stock"], "roads": row["actual_edge"]}
    pairs = []
    for i in (0, *FUTURES):
        seed = ARENA["_key"](811354, row["board"], i) if i else None
        runs = {a: branch(snap, prefix, row, e, seed) for a, e in edges.items()}
        first, second = runs.values()
        assert first[2] == second[2] and all(a == b for a, b in zip(first[1], second[1]))
        assert first[0]["trace"] != second[0]["trace"]
        if i == 0:
            for a, (r, _, _) in runs.items():
                assert all(r[k] == val for k, val in row[a].items()), (row["board"], a, r, row[a])
        pairs.append({"future": i, "seed": seed, **{a: v[0] for a, v in runs.items()}})
    return {
        **{k: row[k] for k in ("board", "seat", "field", "layout", "target")},
        "edges": edges,
        "turn": row["root"]["turn"],
        "deck_at_root": first[2],
        "history_to_root": sha(encode(prefix)),
        "pairs": pairs,
    }


def choice_value(pair, arm, method, seat):
    if method == "win":
        return int(pair[arm]["winner"] == seat)
    h, metric = method.split("_")
    return pair[arm]["checkpoints"][h][metric]


def score(rows):
    methods = [
        "stock",
        "roads",
        *[f"{h}_{k}" for h in HORIZONS for k in ("held", "site", "lead")],
        "win",
    ]
    outcomes = {}
    bootstrap = np.random.default_rng(811354).integers(len(rows), size=(12000, len(rows)))
    for m in methods:
        records = []
        for r in rows:
            games = r["pairs"][1:]
            wins = changed = gains = losses = 0
            for j, test in enumerate(games):
                if m in ARMS:
                    arm = m
                else:
                    training = [p for i, p in enumerate(games) if i != j]
                    scores = {
                        a: sum(choice_value(p, a, m, r["seat"]) for p in training) for a in ARMS
                    }
                    arm = "roads" if scores["roads"] > scores["stock"] else "stock"
                was = test["stock"]["winner"] == r["seat"]
                now = test[arm]["winner"] == r["seat"]
                wins += now
                changed += arm == "roads"
                gains += now and not was
                losses += was and not now
            records.append((wins, changed, gains, losses))
        sums = np.array(records).sum(axis=0).tolist()
        delta = np.array([a - b for _, _, a, b in records]) / len(FUTURES) * 100
        outcomes[m] = dict(
            zip(("wins", "site_edge_selected", "gains", "losses"), sums, strict=True)
        )
        outcomes[m]["delta_pp_ci95_by_board"] = np.quantile(
            delta[bootstrap].mean(axis=1), [0.025, 0.975]
        ).tolist()
    all_new = [(r["seat"], p) for r in rows for p in r["pairs"][1:]]
    alive = {}
    for h in HORIZONS:
        both = [
            (seat, p)
            for seat, p in all_new
            if not any(p[a]["checkpoints"][str(h)]["finished"] for a in ARMS)
        ]
        counts = {}
        for metric in ("held", "site", "lead"):
            decisive = concordant = disagreements = 0
            for seat, p in both:
                old, new = (p[a]["checkpoints"][str(h)][metric] for a in ARMS)
                ow, nw = (p[a]["winner"] == seat for a in ARMS)
                disagreements += old != new
                if old != new and ow != nw:
                    decisive += 1
                    concordant += bool(new > old) == nw
            counts[metric] = {
                "branches_differ": disagreements,
                "also_split_win": decisive,
                "higher_went_on_to_win": concordant,
            }
        alive[str(h)] = {"both_still_playing": len(both), **counts}
    return {
        "positions": len(rows),
        "fresh_pairs": len(all_new),
        "from_previous_panels": {
            field: sum(r["field"] == field for r in rows) for field in ("peers", "mixed")
        },
        "cross_future_choices": outcomes,
        "same_future_before_either_game_ends": alive,
        "journal_sha256": sha(gzip.decompress(JOURNAL.read_bytes())),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    source = originals()
    ident = manifest(source)
    assert len(source) == len({r["layout"] for r in source}) == 19
    if args.mode == "lock":
        assert not LOCK.exists()
        dump(LOCK, ident)
        return
    assert ident == json.loads(LOCK.read_bytes())
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for row in pool.map(collect, source):
                rows.append(row)
                print("Completed position", len(rows), "of", len(source), flush=True)
        JOURNAL.write_bytes(gzip.compress(b"".join(encode(r) + b"\n" for r in rows), mtime=0))
    rows = list(map(json.loads, gzip.decompress(JOURNAL.read_bytes()).splitlines()))
    for r, old in zip(rows, source, strict=True):
        assert all(r[k] == old[k] for k in ("board", "field", "seat", "layout", "target"))
        assert [p["seed"] for p in r["pairs"]] == [
            None,
            *[ARENA["_key"](811354, r["board"], i) for i in FUTURES],
        ]
        for a in ARMS:
            assert all(r["pairs"][0][a][k] == v for k, v in old[a].items())
    result = score(rows)
    summary = HERE / "summary.json"
    if args.mode == "run":
        dump(summary, result)
    else:
        assert result == json.loads(summary.read_bytes())
    if args.mode == "replay":
        assert encode(collect(source[0])) == encode(rows[0])
    print(result, flush=True)


if __name__ == "__main__":
    main()
