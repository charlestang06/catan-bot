"""Seat-three first-pick denial experiment with board-level paired inference."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.multi_plan_policy import MultiPlanPolicy, recipe_placement
from colonist_rl.planner.opening_position_value import setup_stage
from colonist_rl.race_action_effects import _key
from tools import joint_strategy_match, opening_opponent_pool
from tools.fast_paired_study import _configure_worker, _single_thread_environment, _source_digest
from tools.joint_strategy_match import ChanceTape, DRAFT_LINEUPS, finish_game, new_match, play_setup
from tools.joint_strategy_study import validate_pair

from denial import choose_first, city_rate

HERE = Path(__file__).resolve().parent
PROTOCOL = HERE / "protocol.json"
FOCAL = 2
NEXT = 3
ARMS = ("recipe", "denial")


def write(path, obj):
    path.write_text(json.dumps(obj, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n")


def sources():
    files = [Path(__file__), HERE / "denial.py", PROTOCOL, Path(joint_strategy_match.__file__),
             Path(opening_opponent_pool.__file__)]
    return {"base_tree": _source_digest(),
            **{p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}


class ObservedTape(ChanceTape):
    def __init__(self, seed, driver):
        super().__init__(seed, driver, reuse_observations=True)
        self.first = {}

    def step(self, driver, view, action):
        if action.kind in ("BUILD_SETTLEMENT", "BUILD_CITY"):
            key = f"{view.player_id}:{action.kind}"
            self.first.setdefault(key, len(self.rolls))
        return super().step(driver, view, action)


def setup(board, arm, expected=None):
    driver = new_match(board, FOCAL, "hybrid")
    info = {}
    def placement(view, raw):
        if setup_stage(view) != 1:
            return recipe_placement(view, raw)
        start = perf_counter()
        base, challenger, detail = choose_first(view, raw)
        score_ms = 1000 * (perf_counter() - start)
        if expected is not None and detail != expected:
            raise ValueError("first menu decision varied across matched setups")
        if base is not recipe_placement(view, raw):
            raise ValueError("first-pick reference differs from live recipe")
        info.update(root=observation_to_dict(view), detail=detail, score_ms=score_ms)
        return base if arm == "recipe" else challenger

    end, log = play_setup(driver, placement)
    sites = [[b.vertex for b in end.buildings if b.owner == seat] for seat in range(4)]
    rates = [city_rate(end.board, a, b) for a, b in sites]
    return driver, info, {
        "sites": sites, "city_flow": rates,
        "trace": [(r["actor"], r["prompt"], r["action"]["target"]) for r in log],
    }


def game(driver, stream):
    tape = ObservedTape(stream, driver)
    result = finish_game(driver, MultiPlanPolicy(), tape)
    result["first"] = tape.first
    return result


def assignment(job):
    board, domains, smoke = job
    first_driver, info, recipe_setup = setup(board, "recipe")
    shifted = DRAFT_LINEUPS["hybrid"]
    fourth_role = shifted[(board + FOCAL) % len(shifted)]
    case = {"board": board, "fourth_role": fourth_role, "detail": info["detail"],
            "score_ms": info["score_ms"], "setup": {"recipe": recipe_setup}, "tapes": []}
    if not info["detail"]["switch"] and not smoke:
        return case
    case["root"] = info["root"]
    second_driver, _, denial_setup = setup(board, "denial", case["detail"])
    case["setup"]["denial"] = denial_setup
    recipe_trace, denial_trace = recipe_setup["trace"], denial_setup["trace"]
    if recipe_trace[:4] != denial_trace[:4] or (
        (recipe_trace[4] != denial_trace[4]) != info["detail"]["switch"]
    ):
        raise ValueError("changes did not start at the assigned first pick")
    for index, domain in enumerate(domains):
        seed = _key(board, domain, FOCAL)
        outcomes = {}
        for arm, driver in zip(ARMS, (first_driver, second_driver), strict=True):
            if index:
                driver, _, replay = setup(board, arm, case["detail"])
                if replay != case["setup"][arm]:
                    raise ValueError("draft changed between independent continuations")
            outcomes[arm] = game(driver, seed)
        a, b = (outcomes[k] for k in ARMS)
        validate_pair(a,b)
        if not info["detail"]["switch"] and (
            a["trace_sha256"],a["winner"]) != (b["trace_sha256"],b["winner"]):
            raise ValueError("identical smoke policies diverged")
        case["tapes"].append({"seed": seed, "domain": domain, "outcomes": outcomes})
    return case


def summarize(cases):
    changed = [c for c in cases if c["detail"]["switch"]]
    all_tapes = [t for c in changed for t in c["tapes"]]
    result = {
        "screened": len(cases), "changed": len(changed),
        "boards_with_games": sum(bool(c["tapes"]) for c in cases),
        "games_executed": sum(len(c["tapes"]) * 2 for c in cases),
        "changed_pairs": len(all_tapes),
        "latency_ms_median_p95": np.percentile([c["score_ms"] for c in cases],[50,95]).tolist(),
    }
    if not changed:
        return result
    for arm in ARMS:
        rows = [t["outcomes"][arm] for t in all_tapes]
        result[arm] = {
            "focal_wins": sum(r["won"] for r in rows),
            "win_by_seat": [sum(r["winner"] == i for r in rows) for i in range(4)],
            "fourth_city_32": sum(r["first"].get("3:BUILD_CITY",999) <= 32 for r in rows),
            "focal_point_32": sum(min(r["first"].get(f"2:{k}",999)
                                     for k in ("BUILD_SETTLEMENT","BUILD_CITY")) <= 32 for r in rows),
            "actual_fourth_city_flow": mean(c["setup"][arm]["city_flow"][NEXT] for c in changed),
            "actual_focal_city_flow": mean(c["setup"][arm]["city_flow"][FOCAL] for c in changed),
        }
    win_diff = lambda t: int(t["outcomes"]["denial"]["won"]) - int(t["outcomes"]["recipe"]["won"])
    deltas = [mean(win_diff(t) for t in c["tapes"]) if c in changed else 0. for c in cases]
    def interval(values):
        rng = np.random.default_rng(198760)
        x = np.asarray(values)
        return np.quantile(x[rng.integers(len(x),size=(20000,len(x)))].mean(axis=1),[.025,.975]).tolist()
    conditional = [d for c,d in zip(cases,deltas,strict=True) if c["detail"]["switch"]]
    actual = [c["setup"]["denial"]["city_flow"][NEXT] - c["setup"]["recipe"]["city_flow"][NEXT]
              for c in changed]
    result["paired"] = {
        "won_gained": sum(win_diff(t)>0 for t in all_tapes),
        "won_lost": sum(win_diff(t)<0 for t in all_tapes),
        "conditional": mean(conditional), "conditional_95": interval(conditional),
        "all_board": mean(deltas), "all_board_95": interval(deltas),
        "mean_predicted_ceiling_drop": mean(c["detail"]["city_ceiling_reduction"] for c in changed),
        "realized_rival_flow_lower_equal_higher": [sum(v<0 for v in actual),
                                                    sum(v==0 for v in actual),sum(v>0 for v in actual)],
    }
    return result


def run(role,out,workers):
    p = json.loads(PROTOCOL.read_text())
    boards = p["smoke"] if role=="smoke" else list(range(p["fresh_first"],p["fresh_last"]+1))
    domains = [p["domains"][0]] if role=="smoke" else p["domains"]
    manifest = {**p,"role":role,"sources":sources(),"engine":verify_engine_installation()}
    out.mkdir(parents=True,exist_ok=False)
    (out/"cases").mkdir()
    write(out/"manifest.json",manifest)
    cases=[]
    with (_single_thread_environment(),
          ProcessPoolExecutor(max_workers=workers,mp_context=get_context("spawn"),
                              initializer=_configure_worker) as pool):
        for c in pool.map(assignment,((b,domains,role=="smoke") for b in boards)):
            write(out/"cases"/f'{c["board"]}.json',c)
            cases.append(c)
            if len(cases)%24==0 or len(cases)==len(boards):
                print(f'{role} {len(cases)}/{len(boards)} boards, {sum(b["detail"]["switch"] for b in cases)} changed',flush=True)
    if sources()!=manifest["sources"]:
        raise ValueError("source drift during evaluation")
    write(out/"summary.json",summarize(cases))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("role",choices=("smoke","fresh"))
    parser.add_argument("out",type=Path)
    parser.add_argument("--workers",type=int,default=6)
    args=parser.parse_args()
    run(args.role,args.out,args.workers)
