"""Collect complete release-v7 matches, nominations, public predictors and subsequent events."""

import argparse
import gzip
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[1] / "v7-parallel-studies" / "expansion"
sys.path.insert(0, str(ARCHIVE))
import confirmation
import projects
import run
from counsel import alternative

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner.destination_roads import _contest
from colonist_rl.planner.monopoly_policy import _unseen_development
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.race_action_effects import _key
from colonist_rl.settlement_sites import connected_settlement_sites
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape, new_match
from tools.turn_win_study import _action


def public_features(view, site, route):
    board = projects.board_production(view.board)
    buildings = [b for b in view.buildings if b.owner == view.player_id]
    own = next(p for p in view.players if p.player_id == view.player_id)
    ratios = projects.maritime_ratios(board.ports, (b.vertex for b in buildings))
    holdings = np.asarray(view.hand) + sum(
        b.level * projects.site_income(view, b.vertex) for b in buildings
    )
    cost = projects.SETTLEMENT_COST + len(route) * projects.ROAD_COST
    purchase, _ = projects.settlement_payment(holdings, cost, ratios)
    feasible = purchase < projects.HORIZON
    clocks = projects.race_clocks(view, site, _unseen_development(view))
    if clocks is not None:
        finish, denial = clocks
        feasible &= (purchase == 0) | ((purchase < finish) & (purchase < denial))
    connected = connected_settlement_sites(view.board, view.buildings, view.roads, own.player_id)
    distance, _ = _contest(view, [site]).get(site, (4, 0))
    return {
        "road_count": len(route),
        "economic_11": float(feasible.mean()),
        "economic_2": float((feasible & (purchase <= 2)).mean()),
        "own_points": view.own_victory_points,
        "rival_points": max(p.victory_points for p in view.players if p != own),
        "rival_distance": distance,
        "other_sites": len(set(connected) - {site}),
        "settlements_left": own.settlements_left,
    }, clocks is not None


def fresh(board):
    domain, i = divmod(board, 1000)
    seat, table = i // 3 % 4, confirmation.TABLES[i % 3]
    driver = new_match(board, seat, "heuristics" if table == "peer" else table)
    if table == "peer":
        driver.policies = {p: PlannerPolicy(funding=False) for p in driver.policies}
    actor = PlannerPolicy()
    assert actor.identity == "public-planner-v7"
    return (
        driver,
        actor,
        ChanceTape(_key(board, domain, seat), driver, reuse_observations=True),
        seat,
        table,
    )


def nominated(view, action, target, route, seen):
    ctx = view.context
    return bool(
        action.kind == "BUILD_ROAD"
        and target is not None
        and route
        and route[0] == action.target
        and target not in seen
        and ctx.has_rolled
        and ctx.turn_owner == view.player_id
        and not ctx.free_roads
        and ctx.kind in {"TURN", "PLAY_TURN"}
    )


def play(job):
    board, archived = job
    evaluation = board // 1000 == 932418
    driver, actor, tape, seat, table = (confirmation.setup_confirmation if archived else fresh)(
        board
    )
    rows, seen, trace = [], set(), hashlib.sha256()
    if archived:
        assert run.digest(driver.env.game.state.development_listdeck) == archived["deck"]
    for _ in range(5000):
        before = driver.view.context.version
        driver.maybe_offer(focal_policy=actor)
        view = driver.view
        ctx = view.context
        if archived and ctx.version != before:
            trace.update(run.dump(["offer", asdict(ctx.offer)]))
        focal = view.player_id == seat
        action = actor.act(view) if focal else driver.opponent_action()
        target, route = actor.destination_plan.target, actor.destination_plan.route
        original = archived and ctx.version == archived["first"]["version"]
        if original:
            root = archived["first"]
            assert focal and run.compact(action) == root["base"] and target == root["site"]
            assert (
                run.digest(observation_to_dict(view)) == root["observation"]
                and trace.hexdigest() == root["prefix"]
            )
            route = tuple(root["route"])
        eligible = focal and nominated(view, action, target, route, seen)
        if original or (not archived and eligible):
            assert route and route[0] == action.target
            seen.add(target)
            features, has_clocks = public_features(view, target, route)
            row = {
                "site": target,
                "route": route,
                "turn": ctx.turn_number,
                "version": ctx.version,
                "hand": list(view.hand),
                "neighbors": list(projects.board_production(view.board).edges_by_neighbor[target]),
                "features": features,
                "has_clocks": has_clocks,
                "switches": [],
                "builds": [],
                "route_taken": [],
                "last_plan": target,
                "closure": None,
            }
            if original:
                assert features["economic_11"] == root["settle_p_before_end_or_denial"]
                row["public_root"] = observation_to_dict(view)
            if evaluation:
                other = alternative(view, actor, action)
                row["alternative"] = run.compact(other) if other is not None else None
                if other is not None:
                    row["observation"] = run.digest(observation_to_dict(view))
            if archived:
                row["purchase_windows"] = []
                row["bank_purchase_windows"] = []
                row["unique_port_uses"] = []
                row["hand_windows"] = []

            rows.append(row)
        for row in rows:
            since = ctx.turn_number - row["turn"]
            if row["closure"] is not None:
                if (
                    archived
                    and focal
                    and row["closure"][0] == "acquired"
                    and action.kind == "MARITIME_TRADE"
                ):
                    ports = projects.board_production(view.board).ports
                    holdings = [b.vertex for b in view.buildings if b.owner == seat]
                    without = projects.maritime_ratios(
                        ports, (v for v in holdings if v != row["site"])
                    )
                    offered = next(i for i, n in enumerate(action.give) if n)
                    if sum(action.give) < without[offered]:
                        row["unique_port_uses"].append([since, run.compact(action)])
                continue
            if (
                archived
                and focal
                and ctx.has_rolled
                and ctx.turn_owner == seat
                and ctx.kind in {"TURN", "PLAY_TURN"}
            ):
                can_settle = any(
                    a.kind == "BUILD_SETTLEMENT" and a.target == row["site"]
                    for a in view.legal_actions
                )
                own = next(p for p in view.players if p.player_id == seat)
                connected = row["site"] in connected_settlement_sites(
                    view.board, view.buildings, view.roads, seat
                )
                gap = projects.SETTLEMENT_COST - np.asarray(view.hand)
                need = np.maximum(0, gap)
                bank_fundable = False
                if (
                    connected
                    and own.settlements_left
                    and any(a.kind == "MARITIME_TRADE" for a in view.legal_actions)
                ):
                    ports = projects.board_production(view.board).ports
                    ratio = projects.maritime_ratios(
                        ports, (b.vertex for b in view.buildings if b.owner == seat)
                    )
                    buys = int((np.maximum(0, -gap) // ratio).sum())
                    bank_fundable = bool(
                        need.sum() > 0
                        and need.sum() <= buys
                        and view.bank is not None
                        and np.all(need <= view.bank)
                    )
                if can_settle:
                    row["purchase_windows"].append([since, ctx.version, run.compact(action)])
                if bank_fundable:
                    row["bank_purchase_windows"].append([since, ctx.version, run.compact(action)])
                if board in {927592018, 927592104, 927592120}:
                    row["hand_windows"].append(
                        {
                            "own_turn": since // 4,
                            "version": ctx.version,
                            "connected": connected,
                            "stock": own.settlements_left,
                            "hand": list(view.hand),
                            "missing": need.tolist(),
                            "bank_fundable": bank_fundable,
                            "legal": can_settle,
                            "chosen": run.compact(action),
                        }
                    )
            if focal and row["last_plan"] != target:
                row["switches"].append([since, target])
                row["last_plan"] = target
            if focal and action.kind in {
                "BUILD_ROAD",
                "BUILD_CITY",
                "BUILD_SETTLEMENT",
                "BUY_DEVELOPMENT_CARD",
            }:
                row["builds"].append([since, action.kind, action.target])
            if not focal and action.kind == "BUILD_ROAD" and action.target in row["route"]:
                row["route_taken"].append([since, view.player_id, action.target])
            if action.kind == "BUILD_SETTLEMENT":
                if action.target == row["site"]:
                    row["closure"] = [
                        "acquired" if focal else "rival_occupied",
                        since,
                        view.player_id,
                        action.target,
                    ]
                elif action.target in row["neighbors"]:
                    row["closure"] = [
                        "self_adjacent" if focal else "rival_adjacent",
                        since,
                        view.player_id,
                        action.target,
                    ]
        if archived:
            trace.update(
                run.dump([ctx.version, ctx.turn_number, view.player_id, run.compact(action)])
            )
        result = tape.step(driver, view, _action(view, action))
        if result.terminated or result.truncated:
            break
    else:
        raise RuntimeError(f"Game {board} exceeded 5000 steps")
    assert result.terminated and not result.truncated
    end = driver.env.observe(seat)
    scores = list(driver.env._actual_vp())
    assert scores[result.winner] >= 10
    for row in rows:
        row["elapsed_terminal"] = end.context.turn_number - row["turn"]
        near = [
            (b.vertex, b.owner, b.level)
            for b in end.buildings
            if b.vertex == row["site"] or b.vertex in row["neighbors"]
        ]
        row["terminal_buildings"] = near
        row["terminal_connected"] = row["site"] in connected_settlement_sites(
            end.board, end.buildings, end.roads, seat
        )
        if row["closure"] is None:
            assert not near
            row["outcome"] = (
                "open_switched"
                if any(v is not None and v != row["site"] for _, v in row["switches"])
                else "open_at_end"
            )
        else:
            kind, _, who, where = row["closure"]
            assert any((v, p) == (where, who) for v, p, l in near)
            row["outcome"] = kind
        since = row["closure"][1] if row["outcome"] == "acquired" else None
        assert since is None or since % 4 == 0
        row["own_turns"] = None if since is None else since // 4
    if archived:
        assert len(rows) == 1 and rows[0]["own_turns"] == archived["observed"].get("site_turns")
        assert (
            trace.hexdigest() == archived["trace"]
            and scores == archived["scores"]
            and result.winner == archived["winner"]
        )
    return {
        "board": board,
        "seat": seat,
        "table": table,
        "scores": scores,
        "winner": result.winner,
        "sites": rows,
        "intervention": None,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=["archive", "development", "heldout"])
    parser.add_argument("--workers", type=int, default=2, choices=[1, 2])
    args = parser.parse_args()
    verify_engine_installation()
    if args.split == "archive":
        with gzip.open(confirmation.JOURNAL, "rt") as f:
            controls = [json.loads(line)["v7"] for line in f]
        cohort = [
            (r["board"], r)
            for r in controls
            if (first := r["first"])
            and first["base"]["kind"] == "BUILD_ROAD"
            and first["base"] == first["choices"]["expansion"]
        ]
        assert len(cohort) == 23
    else:
        if args.split == "heldout" and not (HERE / "model.json").is_file():
            raise RuntimeError("Fit and freeze development coefficients before collecting holdout")
        start = {"development": 932417000, "heldout": 932418000}[args.split]
        cohort = [(i, None) for i in range(start, start + 96)]
    destination = HERE / f"{args.split}.jsonl.gz"
    with NamedTemporaryFile(dir=HERE, suffix=".partial", delete=False) as spool:
        temporary = Path(spool.name)
    try:
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(max_workers=args.workers, initializer=_configure_worker) as pool,
            temporary.open("wb") as raw,
            gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as out,
        ):
            for game in pool.map(play, cohort):
                out.write(json.dumps(game, separators=(",", ":")).encode() + b"\n")
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
