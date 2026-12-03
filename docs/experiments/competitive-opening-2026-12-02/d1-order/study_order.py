"""Compare the two legal orders of the observed fourth-seat pair on an exact D1 board."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from statistics import mean

import audit
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.multi_plan_policy import MultiPlanPolicy
from colonist_rl.race_action_effects import _key
from replay import implant
from seat4_rank import score_orders
from study import ObservedTape
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import DRAFT_LINEUPS, finish_game, new_match
from tools.joint_strategy_study import validate_pair
from tools.turn_win_study import _step


HERE = Path(__file__).resolve().parent
FIXTURE = HERE.parent / "d1" / "replay.json"
AUDIT = HERE.parent / "d1" / "result.json"
PROTOCOL = HERE / "protocol.json"
SEAT = 3


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SpendTape(ObservedTape):
    def __init__(self, seed, driver):
        super().__init__(seed, driver)
        self.first_spend = None

    def step(self, driver, view, action):
        if view.player_id == SEAT and self.first_spend is None and action.kind in (
            "BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"
        ):
            self.first_spend = len(self.rolls)
        return super().step(driver, view, action)


def play(seed, domain, reverse):
    fixture = json.loads(FIXTURE.read_text())
    rows = json.loads(AUDIT.read_text())["picks"]
    board = audit.add_ports(audit.board_from_rows(fixture["rows"]), fixture["ports"])
    driver = new_match(seed, SEAT, "hybrid")
    implant(driver.env, board)
    if len(rows) != 8:
        raise ValueError("A complete observed snake draft is required")
    order = list(range(len(rows)))
    if reverse:
        order[3:5] = [4, 3]
    sites = (rows[3]["vertex"], rows[4]["vertex"])
    roads = {row["vertex"]: row["road_edge"] for row in rows[3:5]}
    for turn, index in enumerate(order):
        row = rows[index]
        for kind, target in (("BUILD_SETTLEMENT", row["vertex"]), ("BUILD_ROAD", row["road_edge"])):
            view = driver.view
            assert view.player_id == row["seat"] - 1
            assert view.context.kind == kind.replace("BUILD_", "BUILD_INITIAL_")
            if turn == 3 and kind == "BUILD_SETTLEMENT":
                scores = score_orders(view, (sites, sites[::-1]), road_edges=roads)
                selected_score = scores[sites[::-1] if reverse else sites]
            action = next(a for a in view.legal_actions if a.kind == kind and a.target == target)
            _step(driver, action)
    last = driver.env.observe(SEAT)
    hands = [driver.env.observe(i).hand for i in range(4)]
    assert tuple(hands[SEAT]) == tuple(selected_score["grant"])
    assert len(last.buildings) == len(last.roads) == 8
    setup = {
        "sites": sorted((b.owner, b.vertex) for b in last.buildings),
        "roads": sorted((r.owner, r.edge) for r in last.roads),
        "hands": hands, "score": selected_score,
    }
    tape = SpendTape(_key(seed, domain, SEAT), driver)
    result = finish_game(driver, MultiPlanPolicy(), tape)
    assert result["won"] == (result["winner"] == SEAT)
    return {**result, "setup": setup, "first": tape.first, "first_spend": tape.first_spend}


def assignment(job):
    seed, domain = job
    observed, reversed_order = (play(seed, domain, reverse) for reverse in (False, True))
    validate_pair(observed, reversed_order)
    a, b = (row["setup"] for row in (observed, reversed_order))
    assert a["sites"] == b["sites"] and a["roads"] == b["roads"]
    assert a["hands"][:SEAT] == b["hands"][:SEAT] and a["hands"][SEAT] != b["hands"][SEAT]
    roles = DRAFT_LINEUPS["hybrid"]
    shift = (seed + SEAT) % len(roles)
    return {"initialization_seed": seed, "domain": domain, "chance_seed": _key(seed, domain, SEAT),
            "clockwise_opponents": roles[shift:] + roles[:shift],
            "observed": observed, "reversed": reversed_order}


def run(role, output):
    protocol = json.loads(PROTOCOL.read_text())
    seeds = protocol["initialization_seeds"]
    domains = protocol["evaluation_domains"]
    if role == "smoke":
        seeds, domains = seeds[:1], [protocol["smoke_domain"]]
    jobs = [(seed, domain) for seed in seeds for domain in domains]
    output.mkdir(exist_ok=False)
    (output / "cases").mkdir()
    inputs = (Path(__file__), PROTOCOL, FIXTURE, AUDIT, HERE.parent / "replay-fork/replay.py",
              HERE.parent / "retained/seat4_rank.py", HERE.parent / "study.py",
              HERE.parent / "hybrid/tools/joint_strategy_match.py",
              HERE.parent / "hybrid/tools/opening_opponent_pool.py")
    def inputs_hash():
        return {str(path.relative_to(HERE.parent)): digest(path) for path in inputs}
    hashes = inputs_hash()
    manifest = {"jobs": jobs, "sha256": hashes, "engine": verify_engine_installation(), **protocol}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    with _single_thread_environment(), ProcessPoolExecutor(
        max_workers=min(4, len(jobs)), mp_context=get_context("spawn"), initializer=_configure_worker
    ) as workers:
        rows = []
        for row in workers.map(assignment, jobs):
            path = output / "cases" / f'{row["initialization_seed"]}-{row["domain"]}.json'
            path.write_text(json.dumps(row, separators=(",", ":")) + "\n")
            rows.append(row)
    assert inputs_hash() == hashes
    report = {"maps": 1, "pairs": len(rows)}
    for arm in ("observed", "reversed"):
        outcomes = [row[arm] for row in rows]
        def first_point(outcome):
            return min(outcome["first"].get(f"{SEAT}:{kind}", 999)
                       for kind in ("BUILD_CITY", "BUILD_SETTLEMENT"))
        report[arm] = {
            "wins": sum(r["won"] for r in outcomes),
            "grant": outcomes[0]["setup"]["hands"][SEAT],
            "retained_order_score": outcomes[0]["setup"]["score"]["score"],
            "point_by_roll_32": sum(first_point(r) <= 32 for r in outcomes),
            "capped_mean_rolls_to_point_32": mean(min(32, first_point(r)) for r in outcomes),
            "capped_mean_rolls_to_first_spend_32": mean(
                min(32, r["first_spend"] if r["first_spend"] is not None else 32) for r in outcomes
            ),
        }
    flips = [int(r["observed"]["won"]) - int(r["reversed"]["won"]) for r in rows]
    report.update(observed_gains=flips.count(1), observed_losses=flips.count(-1))
    (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=("smoke", "evaluation"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.role, args.output)
