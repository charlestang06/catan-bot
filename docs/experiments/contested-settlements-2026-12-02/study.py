"""Post-setup settlement contest screen and single-decision matched replays."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from multiprocessing import get_context
from pathlib import Path

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.rival_round import ORDINARY, RivalRound, eligible
from colonist_rl.planner.race_to_ten import _PublicRace
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.race_action_effects import _key
from colonist_rl.settlement_sites import (
    connectable_road_edges, connected_settlement_sites, settlement_exclusion,
)
from tools.fast_paired_study import _configure_worker
from tools.joint_strategy_match import ChanceTape, _opponent, new_match, play_setup
from tools.shared_prefix_match import _Trace

REVISION = "50ee89dd5f5f89e4fa4ce72a6ffddd2e2e7cdf9d"
PRIOR = "1c9c2d1184eb635707399d6503ec26ab3bb2fe71"
PANELS = {"smoke": (202612099,), "screen": tuple(range(202612020, 202612044))}
DOMAIN = 221602
TABLE = "mixed"
MIN_PIPS = 6


def geometry(view):
    board = view.board
    free = set(range(len(board.vertices))) - settlement_exclusion(board, view.buildings)
    reach = {}
    for player in view.players:
        sites = {}
        if player.settlements_left:
            sites.update(dict.fromkeys(connected_settlement_sites(
                board, view.buildings, view.roads, player.player_id,
            ), 0))
            if player.roads_left:
                for edge in connectable_road_edges(board, view.buildings, view.roads, player.player_id):
                    for vertex in board.edges[edge]:
                        if vertex in free:
                            sites.setdefault(vertex, 1)
        reach[player.player_id] = sites
    adjacent = [{v} for v in range(len(board.vertices))]
    for a, b in board.edges:
        adjacent[a].add(b)
        adjacent[b].add(a)
    pips = [0] * len(board.vertices)
    for tile, vertices in zip(board.tiles, board.tile_vertices):
        if tile.number:
            for v in vertices:
                pips[v] += 6 - abs(7 - tile.number)
    contests = {}
    for site in reach[view.player_id]:
        if pips[site] < MIN_PIPS:
            continue
        rivals = {
            player: min(reachable[v] for v in adjacent[site] & reachable.keys())
            for player, reachable in reach.items()
            if player != view.player_id and adjacent[site] & reachable.keys()
        }
        if rivals:
            contests[site] = rivals
    return reach[view.player_id], adjacent, pips, contests


def shared_action(view, parent):
    win = immediate_win_action(view)
    if win is not None:
        return win, {}, True
    raw = parent.act(view)
    if not eligible(view) or raw.kind not in ORDINARY:
        return raw, {}, False
    race = _PublicRace(view)
    points = {}
    for action in view.legal_actions:
        if action.kind in ORDINARY and (root := race._project_root(action)) is not None:
            points[action] = race.points(root.state, root.holder)
    if raw not in points:
        return raw, {}, False
    highest = max(points.values())
    tied = {action: value for action, value in points.items() if value == highest}
    return (raw if raw in tied else next(iter(tied))), tied, highest >= race.target


def risk(model, action):
    response = model.forecast(action)
    if response is None:
        return None
    return {p: values[2] for p, values in response.items()}


def observe_end(view, site, adjacent, contests, model, action):
    model.claim_vertices = adjacent[site]
    forecast = risk(model, action)
    remaining = 1.0
    control = {}
    for player in model.order:
        control[player] = 0.20 * remaining if player in contests[site] else 0.0
        remaining -= control[player]
    return {
        "version": view.context.version, "turn": view.context.turn_number,
        "site": site, "block_vertices": sorted(adjacent[site]),
        "forecast": forecast, "control": control,
        "all_sites": {v: sorted(adjacent[v]) for v in contests},
        "all_events": [],
        "events": [], "next_turn": False, "ended": False,
    }


def choose(view, incumbent, tied, adjacent, pips, contests):
    # The intervention is limited to taking a contested legal site now.
    candidates = [
        action for action in tied
        if action.kind == "BUILD_SETTLEMENT" and action.target in contests
    ]
    if not candidates or len(tied) < 2:
        return None
    model = RivalRound(view)
    scores = {}
    for action in candidates:
        site = action.target
        if incumbent.kind == "BUILD_SETTLEMENT" and incumbent.target in adjacent[site]:
            continue
        model.claim_vertices = adjacent[site]
        forecast = risk(model, incumbent)
        if forecast is None:
            return {"covered": False}
        # At most one opponent can deny this vertex in the simulated sequence.
        # The control uses a fixed 0.20 independent hazard per reachable rival.
        scores[action] = (1 - 0.8 ** len(contests[site]), sum(forecast.values()))
    if not scores:
        return None

    def select(column):
        best = max(scores, key=lambda a: (scores[a][column], pips[a.target], -a.target))
        return best if scores[best][column] >= 0.16 else incumbent

    control, forecast = select(0), select(1)
    return {
        "covered": True, "control": control, "forecast": forecast,
        "probabilities": [
            {"site": action.target, "static": static, "forecast": predicted}
            for action, (static, predicted) in scores.items()
        ],
    }


def replay(driver, tape, root, action, sites, adjacent):
    driver, tape = deepcopy(driver), deepcopy(tape)
    trace = _Trace()
    result = trace.step(driver, tape, root, action)
    parent = PublicTurnPlannerPolicy()
    window = True
    events = [[site, root.player_id, action.target] for site in sites
              if action.kind == "BUILD_SETTLEMENT" and action.target in adjacent[site]]
    while not (result.terminated or result.truncated):
        view = result.observation
        if view.context.turn_owner == driver.learner and view.context.turn_number > root.context.turn_number:
            window = False
        if view.player_id == driver.learner:
            action = shared_action(view, parent)[0]
        else:
            action = _opponent(driver, view)
        if window and action.kind == "BUILD_SETTLEMENT":
            for site in sites:
                if action.target in adjacent[site]:
                    events.append([site, view.player_id, action.target])
        result = trace.step(driver, tape, view, action)
    return {**trace.complete(driver, tape, result), "window_builds": events}


def run(job):
    board, seat = job
    driver = new_match(board, seat, TABLE)
    play_setup(driver)
    seed = _key(board, DOMAIN, seat)
    tape = ChanceTape(seed, driver, reuse_observations=True)
    parent = PublicTurnPlannerPolicy()
    trace = _Trace()
    counts = dict(ordinary=0, pass_turns=0, contests=0, direct_contests=0,
                  contest_passes=0, alternatives=0, covered=0, disagreements=0)
    calibration, splits = [], []
    pending = None
    view = driver.view
    while True:
        if pending and view.context.turn_owner == seat and view.context.turn_number > pending["turn"]:
            pending["next_turn"] = True
            pending = None
        if view.player_id == seat:
            action, tied, winning = shared_action(view, parent)
            if eligible(view):
                counts["ordinary"] += 1
                reach, adjacent, pips, contests = geometry(view)
                counts["contests"] += bool(contests)
                counts["direct_contests"] += any(
                    reach[site] == 0 and 0 in rivals.values() for site, rivals in contests.items()
                )
                if action.kind == "END_TURN":
                    counts["pass_turns"] += 1
                    if contests:
                        counts["contest_passes"] += 1
                        site = max(contests, key=lambda v: (-reach[v], pips[v], -v))
                        pending = observe_end(view, site, adjacent, contests, RivalRound(view), action)
                        pending.update(focal_roads_needed=reach[site], rival_roads_needed=contests[site])
                        calibration.append(pending)
                decision = choose(view, action, tied, adjacent, pips, contests) if not winning else None
                if decision:
                    counts["alternatives"] += 1
                    counts["covered"] += decision["covered"]
                    if decision["covered"] and decision["control"] != decision["forecast"]:
                        counts["disagreements"] += 1
                        sites = [row["site"] for row in decision["probabilities"]]
                        split = {"observation": observation_to_dict(view), "points": next(iter(tied.values())),
                                 "probabilities": decision["probabilities"], "arms": {}}
                        for arm in ("control", "forecast"):
                            chosen = decision[arm]
                            split["arms"][arm] = {
                                "action": asdict(chosen), **replay(driver, tape, view, chosen, sites, adjacent),
                            }
                        c, f = (split["arms"][arm]["rolls"] for arm in ("control", "forecast"))
                        assert c[:len(f)] == f[:len(c)]
                        splits.append(split)
        else:
            action = _opponent(driver, view)
            if pending and action.kind == "BUILD_SETTLEMENT":
                for site, vertices in pending["all_sites"].items():
                    if action.target in vertices:
                        pending["all_events"].append([site, view.player_id, action.target])
                if action.target in pending["block_vertices"]:
                    pending["events"].append([view.player_id, action.target])
        result = trace.step(driver, tape, view, action)
        if result.terminated or result.truncated:
            if pending:
                pending["ended"] = True
            return {"board": board, "seat": seat, "seed": seed, "counts": counts,
                    "calibration": calibration, "splits": splits,
                    "baseline": trace.complete(driver, tape, result)}
        view = result.observation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=PANELS)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    manifest = {"revision": REVISION, "prior": PRIOR, "boards": PANELS[args.panel],
                "seats": list(range(4)), "table": TABLE, "domain": DOMAIN,
                "engine": verify_engine_installation(),
                "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "prior_module_sha256": hashlib.sha256(
                    Path(__import__(RivalRound.__module__, fromlist=["RivalRound"]).__file__).read_bytes()
                ).hexdigest()}
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    cases = [(board, seat) for board in PANELS[args.panel] for seat in range(4)]
    with ProcessPoolExecutor(args.workers, mp_context=get_context("spawn"), initializer=_configure_worker) as pool:
        for packet in pool.map(run, cases):
            path = args.out / f'{packet["board"]}-{packet["seat"]}.json'
            path.write_text(json.dumps(packet) + "\n")


if __name__ == "__main__":
    main()
