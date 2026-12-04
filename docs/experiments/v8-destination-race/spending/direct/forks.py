"""Force two simultaneously available settlement choices at independent native roots."""

import argparse
import gzip
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import player
from player import PROOFS, at_pass, pip_value, quote
from repair import ARENA, CORE, identity, project

from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.public_turn_planner import _context_supported
from colonist_rl.planner.race_to_ten import _PublicRace
from colonist_rl.settlement_sites import settlement_exclusion
from tools.fast_paired_study import _configure_worker, _single_thread_environment


def root_choice(view, stock, parent):
    if (
        stock.kind != "BUILD_SETTLEMENT"
        or not _context_supported(view)
        or not 3 <= view.own_victory_points <= 8
    ):
        return None
    options = [a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT" and a != stock]
    if not options or PROOFS["already_winning"](view, stock, parent._finisher):
        return None
    race = _PublicRace(view)
    race.initial = PROOFS["public_bank"](view, race.initial, view.legal_actions)

    def after(action):
        position = project(race, action)
        if not position:
            return None
        state, holder, steps = race._turn(*position, frozenset())
        return (
            state,
            race.points(state, holder),
            at_pass(race, state, holder, False),
            [player.compact(s) for s in steps],
        )

    old = after(stock)
    if old is None or old[1] >= race.target:
        return None
    opened = set(range(len(view.board.vertices))) - settlement_exclusion(view.board, view.buildings)

    def closure(site):
        return opened & {site, *(v for edge in view.board.edges if site in edge for v in edge)}

    memo = {}

    def forecast(pass_view, site):
        key = (pass_view, site)
        if key not in memo:
            memo[key] = quote(pass_view, site)
        return memo[key]

    def risk(site, other, continuation):
        state, _, pass_view, _ = continuation
        open_after = opened - settlement_exclusion(view.board, state.buildings)
        at_target = forecast(pass_view, site) if site in open_after else None
        neighbors = sorted((closure(site) - closure(other)) & open_after)
        quotes = []
        for vertex in neighbors:
            f = forecast(pass_view, vertex)
            exact = [v if s != view.player_id else 0 for s, v in enumerate(f["exact"])]
            quotes.append({"vertex": vertex, "rival_exact": sum(exact), "by_seat": exact})
        peak = max([0.0, *(r["rival_exact"] for r in quotes)])
        return {
            "risk": max(peak, at_target["rival_first"] if at_target else 0.0),
            "target": at_target,
            "unique_vertices": neighbors,
            "rival_quotes": quotes,
        }

    results = []
    for alt in options:
        if any(b.vertex == alt.target and b.owner == race.actor for b in old[0].buildings):
            continue
        completed = after(alt)
        if completed is None or completed[1] < old[1]:
            continue
        pips = pip_value(race, completed[0]) - pip_value(race, old[0])
        if pips < -3:
            continue
        alt_risk = risk(alt.target, stock.target, old)
        stock_risk = risk(stock.target, alt.target, completed)
        advantage = alt_risk["risk"] - stock_risk["risk"] + 0.03 * pips
        results.append(
            {
                "site": alt.target,
                "adjacent": alt.target in closure(stock.target),
                "alternative_risk_after_stock": alt_risk,
                "stock_risk_after_alternative": stock_risk,
                "pip_difference": pips,
                "advantage": round(advantage, 8),
                "future_purchases": completed[3],
            }
        )
    if not results:
        return None
    best = max(results, key=lambda o: (o["adjacent"], o["advantage"], -o["site"]))
    return {
        "version": view.context.version,
        "turn": view.context.turn_number,
        "points": view.own_victory_points,
        "remembered": parent.destination_plan.target,
        "hand": list(view.hand),
        "stock": stock.target,
        "stock_followup": old[3],
        "selected": best["site"],
        "advantage": best["advantage"],
        "recommended": best["advantage"] >= 0.06,
        "eligible_sites": results,
    }


class Actor(PlannerPolicy):
    def __init__(self, active=False):
        super().__init__()
        self.active = active
        self.root = None
        self.stats = Counter()
        self.decisions = []

    def act(self, view):
        move = super().act(view)
        if self.root:
            return move
        found = root_choice(view, move, self)
        if found is None:
            return move
        self.root = found
        if self.active:
            self.stats["fired"] += 1
            self.decisions.append(found)
            self._economy._remaining = ()
            return next(
                a
                for a in view.legal_actions
                if a.kind == "BUILD_SETTLEMENT" and a.target == found["selected"]
            )
        return move


def collect(slot):
    observer = Actor()
    game, ev, _ = ARENA.game(slot, observer)
    if slot["board"] % 1000 < 2:
        ref, history, _ = ARENA.game(slot, PlannerPolicy(), native_stock=True)
        assert ARENA.result(game) == ARENA.result(ref) and ev == history
    return {**slot, "stock": ARENA.result(game), "root": observer.root}


def paired(task):
    entry, index = task
    slot = {k: entry[k] for k in ARENA.SLOT}
    root = entry["root"]
    chance = ARENA.ARENA["_key"](811383, slot["board"], index) if index else None
    suffix = (root["version"], chance) if index else None
    old = Actor()
    base, history, events = ARENA.game(slot, old, suffix)
    new = Actor(True)
    changed, moves, other_events = ARENA.game(slot, new, suffix)
    assert (
        old.root == new.root == root
        and base["deck"] == changed["deck"]
        and all(a == b for a, b in zip(base["rolls"], changed["rolls"]))
    )
    if not index:
        assert ARENA.result(base) == entry["stock"]
    x, y = next((x, y) for x, y in zip(history, moves) if x != y)
    assert x[:4] == y[:4] == [root["version"], root["turn"], slot["seat"], "act"]
    assert x[4]["target"] == root["stock"] and y[4]["target"] == root["selected"]
    board = ARENA.ARENA["corrected_game"]().reset(slot["board"]).board
    choice = next(o for o in root["eligible_sites"] if o["site"] == root["selected"])
    results = {}
    for arm, raw, records, exposure in (
        ("stock", base, events, choice["alternative_risk_after_stock"]),
        ("alternative", changed, other_events, choice["stock_risk_after_alternative"]),
    ):
        unique = set(exposure["unique_vertices"])
        denied = next(
            (
                e
                for e in records
                if e["version"] > root["version"]
                and e["turn"] < root["turn"] + 8
                and e["actor"] != slot["seat"]
                and e["move"] == "BUILD_SETTLEMENT"
                and e["target"] in unique
            ),
            None,
        )
        results[arm] = {
            "end": ARENA.result(raw),
            "at_stock": CORE["first_event"](records, slot, root, root["stock"], board),
            "at_challenger": CORE["first_event"](records, slot, root, root["selected"], board),
            "rival_at_unique": denied,
        }
    return {**slot, "future": index, "suffix": chance, "menu": root, "outcomes": results}


def signature():
    return {
        "parent": identity(),
        "sources": {n: ARENA.sha((HERE / n).read_bytes()) for n in ("forks.py", "PROTOCOL.md")},
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument("--stage", choices=("collect", "forks"), default="collect")
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    manifest = HERE / "freeze.json"
    if args.mode == "lock":
        assert not manifest.exists()
        ARENA.dump(
            manifest, {"source": signature(), "schedule": ARENA.PANEL["schedule"](811382, 48)}
        )
        return
    lock = json.loads(manifest.read_bytes())
    assert lock["source"] == signature()
    if args.stage == "collect":
        func, tasks = collect, lock["schedule"]
    else:
        games = ARENA.read_rows(HERE / "collect.jsonl.gz")
        selected = [
            r
            for f in ("peers", "mixed")
            for r in [q for q in games if q["field"] == f and q["root"]][:4]
        ]
        func, tasks = paired, [(r, i) for r in selected for i in range(4)]
    path = HERE / f"{args.stage}.jsonl.gz"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for r in pool.map(func, tasks):
                rows.append(r)
                if len(rows) % 8 == 0:
                    print(len(rows), "/", len(tasks), flush=True)
        ARENA.write_rows(path, rows)
    rows = ARENA.read_rows(path)
    assert len(rows) == len(tasks)
    report = {"sha256": ARENA.sha(gzip.decompress(path.read_bytes()))}
    if args.stage == "collect":
        assert all(all(r[k] == x for k, x in s.items()) for r, s in zip(rows, tasks, strict=True))
        found = [r for r in rows if r["root"]]
        report.update(
            boards=len(rows),
            with_choice=len(found),
            with_adjacent=sum(
                any(o["adjacent"] for o in r["root"]["eligible_sites"]) for r in found
            ),
            with_recommendation=sum(r["root"]["recommended"] for r in found),
        )
    else:
        for r, (e, i) in zip(rows, tasks, strict=True):
            assert r["board"] == e["board"] and r["future"] == i and r["menu"] == e["root"]
        for group, subset in (
            ("all", rows),
            ("recommended", [r for r in rows if r["menu"]["recommended"]]),
        ):
            score = [
                (
                    int(r["outcomes"]["stock"]["end"]["winner"] == r["seat"]),
                    int(r["outcomes"]["alternative"]["end"]["winner"] == r["seat"]),
                )
                for r in subset
            ]
            report[group] = {
                "boards": len({r["board"] for r in subset}),
                "pairs": len(subset),
                "stock_wins": sum(x for x, y in score),
                "alternative_wins": sum(y for x, y in score),
                "gained": sum(y > x for x, y in score),
                "lost": sum(y < x for x, y in score),
                "unique_rival_builds": {
                    a: sum(r["outcomes"][a]["rival_at_unique"] is not None for r in subset)
                    for a in ("stock", "alternative")
                },
            }
    dest = HERE / f"{args.stage}-summary.json"
    if args.mode == "run":
        ARENA.dump(dest, report)
    else:
        assert report == json.loads(dest.read_bytes())
    if args.mode == "replay" and rows:
        i = next((i for i, r in enumerate(rows) if r.get("root")), 0)
        assert ARENA.encode(func(tasks[i])) == ARENA.encode(rows[i])
    print(report, flush=True)


if __name__ == "__main__":
    main()
