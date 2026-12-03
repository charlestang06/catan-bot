"""Matched all-seat games for an additional first-settlement candidate."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from multiprocessing import get_context
from pathlib import Path
from time import perf_counter

import colonist_rl

HERE = Path(__file__).resolve().parent
REPO = Path(colonist_rl.__file__).resolve().parents[2]
PRIOR = Path(os.environ.get("CATAN_COMPETITIVE_OPENING",
             REPO / "docs/experiments/competitive-opening-2026-12-02")).resolve()
sys.path[:0] = [str(PRIOR / "hybrid"), str(PRIOR / "retained")]

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.contracts import RESOURCES
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.multi_plan_policy import MultiPlanPolicy, recipe_placement
from colonist_rl.planner.opening_position_value import opening_slate, setup_stage
from colonist_rl.race_action_effects import _key
from colonist_rl.settlement_sites import settlement_exclusion
from colonist_rl.successor_features import _second_setup_grant
from tools import joint_strategy_match, opening_opponent_pool
from tools.fast_paired_study import _configure_worker, _single_thread_environment, _source_digest
from tools.joint_strategy_match import ChanceTape, DRAFT_LINEUPS, finish_game, new_match, play_setup
from tools.joint_strategy_study import validate_pair

from fallback import evaluate_root
from order_only import order_recipe

ARMS = ("recipe", "slate4", "recipe5", "fallback5")
ROLES = ("smoke", "fresh", "stratified", "confirmation")
POINTS = {"BUILD_CITY", "BUILD_SETTLEMENT"}
SPENDS = POINTS | {"BUILD_ROAD", "BUY_DEVELOPMENT_CARD"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def write(path, value):
    path.write_text(encode(value) + "\n")


def sources(protocol_path):
    if Path(joint_strategy_match.__file__).resolve() != PRIOR / "hybrid/tools/joint_strategy_match.py":
        raise ValueError("qualified hard-pool game runner is required")
    return {
        "base_tree": _source_digest(), "protocol": sha(protocol_path),
        "harness": sha(Path(__file__)), "fallback": sha(HERE / "fallback.py"),
        "joint_strategy_match": sha(Path(joint_strategy_match.__file__)),
        "opening_opponent_pool": sha(Path(opening_opponent_pool.__file__)),
        "order_only": sha(PRIOR / "retained/order_only.py"),
        "seat4_rank": sha(PRIOR / "retained/seat4_rank.py"),
    }


def snapshot(journal):
    return tuple((entry["actor"], entry["prompt"], entry["action"]["target"]) for entry in journal)


def focal_sites_and_roads(trace, seat):
    steps = [item for item in trace if item[0] == seat]
    if [s[1] for s in steps] != ["BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"] * 2:
        raise ValueError("need a completed setup with two exact site/road pairs")
    return tuple(s[2] for s in steps[::2]), tuple(s[2] for s in steps[1::2])


def discounted_harbors(view, action):
    ratio = sum(action.give)
    if ratio >= 4:
        return None
    resource, = (r for r, amount in zip(RESOURCES, action.give, strict=True) if amount)
    owned = {b.vertex for b in view.buildings if b.owner == view.player_id}
    prices = [sorted(p.vertices) for p in view.board.ports
              if p.ratio == ratio and p.resource in (None, resource) and owned.intersection(p.vertices)]
    if not prices:
        raise ValueError("discounted maritime trade requires a compatible owned harbor")
    return {"ratio": ratio, "give": resource, "receive": action.receive, "ports": sorted(prices)}


def continuation(driver, seed):
    tape = ChanceTape(seed, driver, reuse_observations=True)
    spends, trades = [], []

    def observe(view, action):
        if action.kind in SPENDS:
            spends.append({"roll": len(tape.rolls), "version": view.context.version,
                           "kind": action.kind, "target": action.target})
        if action.kind == "MARITIME_TRADE":
            info = discounted_harbors(view, action)
            if info:
                trades.append({"roll": len(tape.rolls), "version": view.context.version, **info})

    result = finish_game(driver, MultiPlanPolicy(), tape, on_focal=observe)
    if result["won"] != (result["winner"] == driver.learner):
        raise ValueError("winner encoding is inconsistent")
    point_rolls = [e["roll"] for e in spends if e["kind"] in POINTS]
    return {
        **result, "spends": spends, "trades": trades, "chance_seed": seed,
        "first_spend_roll": spends[0]["roll"] if spends else None,
        "first_point_roll": point_rolls[0] if point_rolls else None,
        "second_point_roll": point_rolls[1] if len(point_rolls) >= 2 else None,
    }


def target_realization(end, first, road, info, outcome):
    """Evaluate a nominated site and distinguish owning its harbor from using its price."""
    target = info.get("target")
    row = {"target": target, "port": None, "owned_at_setup": False, "open_after_setup": False,
           "one_road_reachable": False, "settled_roll": None, "harbor_settled_roll": None,
           "eligible_trade_roll": None, "attributable_trade_roll": None}
    if target is None:
        return row
    own = {b.vertex for b in end.buildings if b.owner == end.player_id}
    board = end.board
    row["owned_at_setup"] = target in own
    row["open_after_setup"] = target not in settlement_exclusion(board, end.buildings)
    middle, = (v for v in board.edges[road] if v != first)
    candidate_edge = tuple(sorted((middle, target)))
    if row["open_after_setup"] and candidate_edge in board.edges:
        occupied = {r.edge for r in end.roads}
        others = {b.vertex for b in end.buildings if b.owner != end.player_id}
        row["one_road_reachable"] = middle not in others and board.edges.index(candidate_edge) not in occupied
    settlements = [(s["target"], s["roll"]) for s in outcome["spends"] if s["kind"] == "BUILD_SETTLEMENT"]
    row["settled_roll"] = 0 if target in own else next((roll for v, roll in settlements if v == target), None)
    port = next((p for p in board.ports if target in p.vertices), None)
    if port:
        endpoints = sorted(port.vertices)
        row["port"] = {"vertices": endpoints, "resource": port.resource, "ratio": port.ratio}
        row["harbor_settled_roll"] = (0 if own.intersection(endpoints) else
                                     next((roll for v, roll in settlements if v in endpoints), None))
        row["eligible_trade_roll"] = next((t["roll"] for t in outcome["trades"] if endpoints in t["ports"]), None)
        row["attributable_trade_roll"] = next((t["roll"] for t in outcome["trades"] if t["ports"] == [endpoints]), None)
    return row


def simulate_assignment(board, seat, domain, *, make_driver=new_match, replay_identity=False):
    """Evaluate once at a public root, replay each distinct nominal first site, then share identical games."""
    root = proposal = selection = None
    score_ms = live_recipe_ms = None
    seed = _key(board, domain, seat)

    def original(view, raw):
        nonlocal root, proposal, selection, score_ms, live_recipe_ms
        if setup_stage(view) != 1:
            return recipe_placement(view, raw)
        root, proposal = view, raw
        started = perf_counter()
        base = recipe_placement(view, raw)
        live_recipe_ms = 1000 * (perf_counter() - started)
        started = perf_counter()
        selection = evaluate_root(view, raw)
        score_ms = 1000 * (perf_counter() - started)
        legal = {a.target for a in view.legal_actions}
        choices = selection["arms"]
        slate = [entry.action.target for entry in opening_slate(view, raw)]
        assert selection["slate4"] == slate
        assert set(choices) == set(ARMS) and all(v in legal for v in choices.values())
        assert len(slate) == 4 and len(set(slate)) == 4
        assert choices["recipe"] == base.target and choices["slate4"] in slate
        for nominee_key, arm in (("recipe_extra", "recipe5"), ("fallback_extra", "fallback5")):
            extra = selection[nominee_key]
            assert extra in legal - set(slate) and choices[arm] in [*slate, extra]
        return base

    reference_driver = make_driver(board, seat, "hybrid")
    reference_end, journal = play_setup(reference_driver, original)
    reference_trace = snapshot(journal)
    reference = (reference_driver, reference_end, reference_trace)
    if root is None:
        raise ValueError("driver did not expose the focal first-settlement root")
    prefix_length = 2 * seat

    def check_root(view, raw):
        assert view == root and raw == proposal

    def branch(first):
        if first == selection["arms"]["recipe"]:
            match, end, nominal = reference
        else:
            match = make_driver(board, seat, "hybrid")

            def force_first(view, raw):
                if setup_stage(view) == 1:
                    check_root(view, raw)
                    return next(a for a in view.legal_actions if a.target == first)
                return recipe_placement(view, raw)

            end, log = play_setup(match, force_first)
            nominal = snapshot(log)
        assert nominal[:prefix_length] == reference_trace[:prefix_length]
        sites, roads = focal_sites_and_roads(nominal, seat)
        assert sites[0] == first
        actual = nominal
        order_ms = 0.0
        if seat == 3:
            started = perf_counter()
            plan = order_recipe(root, sites, dict(zip(sites, roads, strict=True)))
            order_ms = 1000 * (perf_counter() - started)
            if plan.sites != sites:
                match = make_driver(board, seat, "hybrid")

                def ordered(view, raw):
                    if setup_stage(view) == 1:
                        check_root(view, raw)
                    return plan.act(view, raw)

                end, log = play_setup(match, ordered)
                actual = snapshot(log)
            chosen, attached_roads = focal_sites_and_roads(actual, seat)
            assert actual[:prefix_length] == nominal[:prefix_length] and chosen == plan.sites
            assert dict(zip(chosen, attached_roads, strict=True)) == dict(zip(sites, roads, strict=True))
        chosen, attached_roads = focal_sites_and_roads(actual, seat)
        assert end.hand == _second_setup_grant(replace(root, bank=None), chosen[1])
        return match, end, {
            "first_site": first, "pair": chosen, "roads": attached_roads, "setup": actual,
            "nominal_pair": sites, "nominal_roads": roads, "nominal_setup": nominal, "grant": end.hand,
            "order_ms": order_ms, "branch": hashlib.sha256(encode(actual).encode()).hexdigest(),
        }

    setups = {}
    outcomes = {}
    played = 0
    for first in dict.fromkeys(selection["arms"][arm] for arm in ARMS):
        match, end, data = branch(first)
        first_road = data["nominal_roads"][0]
        forecast = selection["candidates"][str(first)]
        if forecast["road"] != first_road:
            raise ValueError(f"site {first} predicted road {forecast['road']} but played road {first_road}")
        key = data["branch"]
        if key not in outcomes:
            outcomes[key] = continuation(match, seed)
            played += 1
        elif replay_identity:
            assert continuation(match, seed) == outcomes[key]
            played += 1
        data["candidate_target"] = target_realization(
            end, first, first_road, forecast, outcomes[key]
        )
        setups[first] = data
    for outcome in outcomes.values():
        validate_pair(outcomes[next(iter(outcomes))], outcome)

    if replay_identity:
        # Independently replay the recipe arm's complete legal action sequence on smoke.
        match = make_driver(board, seat, "hybrid")
        expected = setups[selection["arms"]["recipe"]]
        trace = expected["setup"]
        def recorded(view, raw):
            _, kind, target = trace[len(view.buildings) + len(view.roads)]
            assert kind == view.context.kind
            return next(a for a in view.legal_actions if a.target == target)
        _, log = play_setup(match, recorded)
        assert snapshot(log) == trace and continuation(match, seed) == outcomes[expected["branch"]]
        played += 1

    roles = DRAFT_LINEUPS["hybrid"]
    shift = (board + seat) % len(roles)
    return {
        "board": board, "seat": seat, "table": "hybrid", "opponents_clockwise": roles[shift:] + roles[:shift],
        "chance_seed": seed, "domain": domain, "root": observation_to_dict(root), "raw_first": proposal.target,
        "selection": selection, "selection_wall_ms": score_ms, "live_recipe_ms": live_recipe_ms,
        "arms": {arm: setups[selection["arms"][arm]] for arm in ARMS},
        "outcomes": outcomes, "games_executed": played,
    }


def assignment(job):
    return simulate_assignment(*job[:3], replay_identity=job[3])


def run(role, output, workers, protocol_path):
    protocol = json.loads(protocol_path.read_text())
    boards = protocol[role + "_boards"]
    seats = protocol["seats"]
    assert len(set(boards)) == len(boards) and len(boards) > 0 and sorted(seats) == list(range(4))
    before = sources(protocol_path)
    manifest = {"protocol": protocol, "role": role, "boards": boards, "seats": seats, "workers": workers,
                "arms": ARMS, "sources": before, "engine": verify_engine_installation()}
    output.mkdir(parents=True, exist_ok=False)
    (output / "cases").mkdir()
    write(output / "manifest.json", manifest)
    jobs = [(board, seat, protocol["chance_domain"], role == "smoke") for board in boards for seat in seats]
    physical = 0
    unique = 0
    with _single_thread_environment(), ProcessPoolExecutor(
        max_workers=workers, mp_context=get_context("spawn"), initializer=_configure_worker
    ) as pool:
        for i, case in enumerate(pool.map(assignment, jobs), 1):
            path = output / "cases" / f"{case['board']}-{case['seat'] + 1}.json"
            write(path, case)
            physical += case["games_executed"]
            unique += len(case["outcomes"])
            if i % 16 == 0 or i == len(jobs):
                print(f"{role}: {i}/{len(jobs)} seats, {physical} complete games", flush=True)
    if before != sources(protocol_path):
        raise ValueError("source files changed during the run")
    write(output / "completion.json", {"assignments": len(jobs), "arm_outcomes": len(ARMS) * len(jobs),
                                      "unique_continuations": unique, "games_executed": physical})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=ROLES)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--protocol", type=Path, default=HERE / "protocol.json")
    args = parser.parse_args()
    run(args.role, args.output, args.workers, args.protocol)
