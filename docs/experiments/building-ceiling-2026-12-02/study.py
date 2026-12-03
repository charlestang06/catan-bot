"""Audit and replay naturally reached development-card spending menus."""

import argparse
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.midgame_spending import _pips
from colonist_rl.planner import PlannerPolicy
from colonist_rl.race_action_effects import _key
from colonist_rl.race_ssl import post_roll_decision
from tools.joint_strategy_match import ChanceTape, _opponent, new_match
from tools.midgame_spending_study import _source_identity
from tools.trade_to_build_screen import _routes

PANELS = {"smoke": range(169370000, 169370001),
          "development": range(169370100, 169370108),
          "holdout": range(169370200, 169370216)}
BUY, HOLD = "BUY_DEVELOPMENT_CARD", "END_TURN"
BUILDS = {"BUILD_CITY", "BUILD_SETTLEMENT"}


def independent_size(nodes, neighbors):
    """König's theorem for the standard board's bipartite vertex graph."""
    colors = {}
    for vertex in sorted(nodes):
        if vertex in colors:
            continue
        colors[vertex] = 0
        queue = [vertex]
        for current in queue:
            for other in sorted(neighbors[current] & nodes):
                if other not in colors:
                    colors[other] = 1 - colors[current]
                    queue.append(other)
                assert colors[current] != colors[other]
    matching = {}

    def augment(vertex, visited):
        for other in sorted(neighbors[vertex] & nodes):
            if other in visited:
                continue
            visited.add(other)
            if other not in matching or augment(matching[other], visited):
                matching[other] = vertex
                return True
        return False

    for vertex in colors:
        if colors[vertex] == 0:
            augment(vertex, set())
    return len(nodes) - len(matching)


def ceiling(view):
    seat = view.player_id
    player = next(p for p in view.players if p.player_id == seat)
    own = {b.vertex: b.level for b in view.buildings if b.owner == seat}
    rival = {b.vertex for b in view.buildings if b.owner != seat}
    occupied = set(own) | rival
    neighbors = [set() for _ in view.board.vertices]
    traversable = [set() for _ in view.board.vertices]
    road_owners = {r.edge: r.owner for r in view.roads}
    sources = set(own)
    for edge, (a, b) in enumerate(view.board.edges):
        neighbors[a].add(b)
        neighbors[b].add(a)
        owner = road_owners.get(edge)
        if owner in (None, seat) and a not in rival and b not in rival:
            traversable[a].add(b)
            traversable[b].add(a)
        if owner == seat:
            sources.update({a, b} - rival)
    queue = sorted(sources)
    for vertex in queue:
        for other in sorted(traversable[vertex] - sources):
            sources.add(other)
            queue.append(other)
    sites = {v for v in sources - occupied if not neighbors[v] & occupied}
    extra = independent_size(sites, neighbors)
    city_cap = sum(level == 2 for level in own.values()) + player.cities_left
    sites_cap = min(len(own) + extra, city_cap + player.settlements_left
                    + sum(level == 1 for level in own.values()))
    buildings = sites_cap + min(sites_cap, city_cap)
    awards = 2 * (player.has_longest_road + player.has_largest_army)
    hidden = view.own_victory_points - player.victory_points
    assert player.victory_points == sum(own.values()) + awards
    return {"buildings": buildings, "known_hidden": hidden, "awards": awards,
            "with_known": buildings + hidden + awards, "reachable_sites": len(sites),
            "compatible_sites": extra}


def build_route(driver, view):
    direct = [a for a in view.legal_actions if a.kind in BUILDS]
    trades = [(trade, build) for trade, _, _, build in _routes(driver, view).values()]
    if direct:
        return (max(direct, key=lambda a: _pips(view, a)),)
    return max(trades, key=lambda pair: _pips(view, pair[-1]), default=())


def replay(snapshot, parent, route, seed):
    driver = deepcopy(snapshot)
    planner = deepcopy(parent)
    tape = ChanceTape(seed, driver, reuse_observations=True)
    view = driver.view
    root_turn = view.context.turn_number
    same_turn = []
    result = None
    remaining = iter(route)
    while result is None or not (result.terminated or result.truncated):
        forced = next(remaining, None)
        action = forced
        if action is None:
            action = planner.act(view) if view.player_id == driver.learner else _opponent(driver, view)
        assert action in view.legal_actions
        if view.context.turn_number == root_turn:
            same_turn.append(asdict(action))
        result = tape.step(driver, view, action)
        view = result.observation
    assert next(remaining, None) is None
    assert result.terminated and not result.truncated and result.winner is not None and not driver.offers
    final = driver.env.observe(driver.learner)
    return {"won": result.winner == driver.learner, "winner": result.winner,
            "vp": final.own_victory_points, "same_turn": same_turn}


def assignment(args):
    board, seat = args
    lineup = "heuristics" if (board + seat) % 2 == 0 else "mixed"
    driver = new_match(board, seat, lineup)
    planner = PlannerPolicy()
    prefix = ChanceTape(_key(board, seat, 0), driver, reuse_observations=True)
    counts = Counter()
    captured = {}
    while True:
        view = driver.view
        if view.player_id == seat:
            action = planner.act(view)
            if post_roll_decision(view) and view.own_victory_points >= 4:
                menu = {a.kind: a for a in view.legal_actions if a.kind in (BUY, HOLD)}
                if BUY in menu and HOLD in menu:
                    proof = ceiling(view)
                    limit = proof["with_known"]
                    stratum = "nine" if limit == 9 else "lower" if limit < 9 else "open"
                    build = build_route(driver, view)
                    key = stratum + ("/three_way" if build else "/buy_hold")
                    counts[key] += 1
                    if key not in captured:
                        routes = {"buy": (menu[BUY],), "hold": (menu[HOLD],)}
                        if build:
                            routes["build"] = build
                        incumbent = next((k for k, route in routes.items() if route == (action,)), "raw")
                        if incumbent == "raw":
                            routes["raw"] = (action,)
                        seeds = [_key(board, seat, view.context.version, 1, i) for i in range(2)]
                        captured[key] = {
                            "public_observation": observation_to_dict(view), "proof": proof,
                            "incumbent": incumbent, "rule": "buy" if stratum == "nine" else incumbent,
                            "seeds": seeds,
                            "routes": {k: [asdict(a) for a in route] for k, route in routes.items()},
                            "games": {k: [replay(driver, planner, route, seed) for seed in seeds]
                                      for k, route in routes.items()},
                        }
        else:
            action = _opponent(driver, view)
        result = prefix.step(driver, view, action)
        assert not result.truncated and not driver.offers
        if result.terminated:
            return {"board": board, "seat": seat, "lineup": lineup,
                    "counts": counts, "captured": captured}


def comparison(rows, keys, left, right):
    by_board = defaultdict(list)
    for row in rows:
        for key, case in row["captured"].items():
            if key not in keys:
                continue
            games = case["games"]
            a = case[left[1:]] if left.startswith("@") else left
            b = case[right[1:]] if right.startswith("@") else right
            if a in games and b in games:
                by_board[row["board"]].append(
                    [(int(x["won"]), int(y["won"])) for x, y in zip(games[a], games[b], strict=True)]
                )
    if not by_board:
        return None
    pairs = [pair for cases in by_board.values() for case in cases for pair in case]
    counts = np.array([(sum(y - x for case in cases for x, y in case),
                        sum(map(len, cases))) for cases in by_board.values()])
    indices = np.random.default_rng(169370).integers(len(counts), size=(20000, len(counts)))
    draws = counts[indices].sum(axis=1)
    return {"boards": len(by_board), "roots": sum(map(len, by_board.values())), "pairs": len(pairs),
            "left_wins": sum(x for x, _ in pairs), "right_wins": sum(y for _, y in pairs),
            "gains": sum(y > x for x, y in pairs), "losses": sum(x > y for x, y in pairs),
            "right_minus_left_95": np.quantile(draws[:, 0] / draws[:, 1], (.025, .975)).tolist()
            if len(by_board) > 1 else None}


def summarize(rows):
    counts = Counter()
    roots = Counter()
    for row in rows:
        counts.update(row["counts"])
        roots.update(row["captured"].keys())
    nine = [k for k in counts if k.startswith("nine/")]
    return {"assignments": len(rows), "menus": counts, "roots": roots,
            "three_way": {k: {f"{a}_to_{b}": comparison(rows, [k], a, b)
                             for a, b in [("hold", "buy"), ("build", "buy"), ("hold", "build")]}
                          for k in counts if k.endswith("/three_way")},
            "nine_buy_hold": comparison(rows, ["nine/buy_hold"], "hold", "buy"),
            "nine_rule": comparison(rows, nine, "@incumbent", "@rule"),
            "nine_changes": sum(case["rule"] != case["incumbent"] for row in rows
                                for key, case in row["captured"].items() if key in nine),
            "nine_rule_by_lineup": {
                lineup: comparison([r for r in rows if r["lineup"] == lineup],
                                   nine, "@incumbent", "@rule")
                for lineup in ("heuristics", "mixed")}}


def provenance(panel):
    script = Path(__file__).resolve()
    revision = script.parents[3] / "REVISION"
    head = (revision.read_text() if revision.exists() else subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True)).strip()
    return {**_source_identity(), "head": head,
        "study_sha256": hashlib.sha256(script.read_bytes()).hexdigest(),
        "engine": verify_engine_installation(), "boards": list(PANELS[panel])}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("panel", choices=PANELS)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    source = provenance(args.panel)
    (args.output / "source.json").write_text(json.dumps(source, indent=2) + "\n")
    rows = []
    jobs = [(board, seat) for board in PANELS[args.panel] for seat in range(4)]
    journal = args.output / "cases.jsonl"
    with journal.open("x") as stream, ProcessPoolExecutor(max_workers=args.workers) as pool:
        for row in pool.map(assignment, jobs):
            rows.append(row)
            stream.write(json.dumps(row, allow_nan=False) + "\n")
            stream.flush()
    # Other investigations can add unrelated tools during this run.
    after = provenance(args.panel)
    assert all(after[k] == source[k] for k in
               ("head", "package_source_sha256", "study_sha256", "engine", "boards"))
    for module in ("joint_strategy_match", "midgame_spending_audit",
                   "midgame_spending_study", "trade_to_build_screen"):
        path = f"tools/{module}.py"
        assert after["tool_sha256"][path] == source["tool_sha256"][path]
    summary = summarize(rows)
    summary["journal_sha256"] = hashlib.sha256(journal.read_bytes()).hexdigest()
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
