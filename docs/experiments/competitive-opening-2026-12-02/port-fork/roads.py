"""Paired first-road counterfactuals on two public high-level Catan boards."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from statistics import mean, median
from time import perf_counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in [ROOT / "hybrid", ROOT / "replay-fork", ROOT / "d1", ROOT]:
    sys.path.insert(0, str(path))

from audit import add_ports, board_from_rows
from audit_brazil_final import board_and_sites, road_destinations
from replay import CaioPrefix, implant
from study import ObservedTape
from colonist_rl.contracts import RESOURCES
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.multi_plan_policy import MultiPlanPolicy, recipe_placement
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.race_action_effects import _key
from colonist_rl.settlement_sites import settlement_exclusion
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools import joint_strategy_match
from tools.joint_strategy_match import DRAFT_LINEUPS, new_match, play_setup, finish_game
from tools.joint_strategy_study import validate_pair


def load(path):
    return json.loads(path.read_text())


def write(path, data):
    path.write_text(json.dumps(data, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n")


P = load(HERE / "protocol.json")
ARMS = P["arms"]


def source_manifest():
    paths = [HERE / "protocol.json", Path(__file__), ROOT / "replay-fork/replay.py",
             ROOT / "d1/audit.py", ROOT / "d1/replay.json", ROOT / "d1/result.json",
             ROOT / "audit_brazil_final.py", ROOT / "brazil-2024-final.json",
             ROOT / "brazil-2024-final-audit.json", ROOT / "study.py",
             ROOT / "hybrid/tools/joint_strategy_match.py", ROOT / "hybrid/tools/opening_opponent_pool.py"]
    assert Path(joint_strategy_match.__file__).resolve() == paths[-2]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def root_info(name):
    if name == "d1-noisepond":
        case = load(ROOT / "d1/replay.json")
        board = add_ports(board_from_rows(case["rows"]), case["ports"])
        pick = load(ROOT / "d1/result.json")["picks"][0]
        return board, None, (pick["vertex"], pick["road_edge"], pick["legal_road_edges"])
    board, sites = board_and_sites()
    caio = next(pair for pair in sites[0] if pair[0] == int(name.rsplit("-",1)[1]))
    audit = load(ROOT / "brazil-2024-final-audit.json")
    root = next(r for r in audit["conditional_roots"] if r["caio_first_vertex"] == caio[0]
                and r["felipe_settlement_number"] == 1)
    return board, caio, (root["chosen_vertex"], root["chosen_road_edge"], root["legal_following_road_edges"])


def eligible_ports(view, action):
    """Prices below 4 are identifiable. A trade does not name a particular harbor."""
    ratio = sum(action.give)
    resource, = [r for r, n in zip(RESOURCES, action.give, strict=True) if n]
    owned = {b.vertex for b in view.buildings if b.owner == view.player_id}
    eligible = set()
    if ratio < 4:
        for p in view.board.ports:
            if owned.intersection(p.vertices) and p.ratio == ratio and p.resource in (None, resource):
                eligible.add(tuple(sorted(p.vertices)))
        assert eligible, (ratio, resource, owned)
    return ratio, resource, eligible


def run_game(name, rotation, domain, arm):
    board, caio, (site, human, trusted_legal) = root_info(name)
    seat = P["focal_seat"][name] - 1
    seed = P["seeds"][rotation]
    driver = new_match(seed, seat, P["table"])
    implant(driver.env, board)
    if caio:
        driver.policies[0] = CaioPrefix(driver.policies[0], *caio)
    root = {}
    def pick(view, raw):
        mine = [b.vertex for b in view.buildings if b.owner == seat]
        if view.context.kind == "BUILD_INITIAL_SETTLEMENT" and not mine:
            return next(a for a in view.legal_actions if a.target == site)
        if view.context.kind != "BUILD_INITIAL_ROAD" or mine != [site]:
            return recipe_placement(view, raw)
        assert not root and sorted(a.target for a in view.legal_actions) == sorted(trusted_legal)
        start = perf_counter()
        repeated = PublicTurnPlannerPolicy().act(view)
        raw_ms = 1000 * (perf_counter() - start)
        assert repeated is raw
        action = next(a for a in view.legal_actions if a.target == human) if arm == "human" else raw
        choices = {}
        for alternative in view.legal_actions:
            destinations = road_destinations(view, site, alternative.target)
            choices[str(alternative.target)] = [
                d["vertex"] for d in destinations if d["ports"]
            ]
        root.update(site=site, human=human, raw=raw.target, chosen=action.target,
                    legal=sorted(trusted_legal), contact_vertices=choices, raw_ms=raw_ms)
        return action

    view, journal = play_setup(driver, pick)
    assert root and len(journal) == 16
    blocked = settlement_exclusion(view.board, view.buildings)
    setup_buildings = [(b.owner, b.vertex) for b in view.buildings]
    all_contacts = sorted({v for vs in root["contact_vertices"].values() for v in vs})
    contacts = {v: tuple(sorted(next(p.vertices for p in board.ports if v in p.vertices))) for v in all_contacts}
    owns_at_setup = {v: b.owner for v in all_contacts for b in view.buildings if b.vertex == v}
    setup_live = {}
    used_edges = {r.edge for r in view.roads}
    for e, targets in root["contact_vertices"].items():
        via = next(v for v in board.edges[int(e)] if v != site)
        setup_live[e] = [v for v in targets if v not in blocked and
                         board.edges.index(tuple(sorted((via,v)))) not in used_edges]
    settlements = []
    trades = []
    def log_action(v, action):
        if action.kind == "BUILD_SETTLEMENT":
            settlements.append([action.target, len(tape.rolls)])
        if action.kind == "MARITIME_TRADE":
            ratio, resource, harbor_ids = eligible_ports(v, action)
            if harbor_ids:
                trades.append([len(tape.rolls), ratio, resource, sorted(harbor_ids)])

    tape_seed = _key(seed, domain, seat)
    tape = ObservedTape(tape_seed, driver)
    outcome = finish_game(driver, MultiPlanPolicy(), tape, on_focal=log_action)
    hitrd = [tape.first[f"{seat}:{k}"] for k in ["BUILD_SETTLEMENT","BUILD_CITY"] if f"{seat}:{k}" in tape.first]
    metrics = {}
    for arm_name, edge in [("published",human),("chosen",root["chosen"])]:
        targets = root["contact_vertices"][str(edge)]
        harbors = {contacts[v] for v in targets}
        reached = {v: 0 for v in targets if owns_at_setup.get(v) == seat}
        reached.update({v: rolls for v, rolls in settlements if v in targets})
        acquired = ({contacts[v] for v in reached} |
                    {harbor for harbor in harbors
                     if any(v in harbor and owner == seat for owner, v in setup_buildings) or
                     any(v in harbor for v, _ in settlements)})
        used = [t for t in trades if harbors.intersection(map(tuple,t[3]))]
        required = [t for t in used if set(map(tuple,t[3])) <= harbors]
        metrics[arm_name] = {"contacts":targets, "free_after_setup":setup_live[str(edge)],
            "contact_settled_by_roll":reached, "target_harbors_acquired":sorted(acquired),
            "eligible_trades":len(used), "attributable_trades":len(required),
            "first_attributable_trade_roll":required[0][0] if required else None}
    return {**outcome, "root":root, "tape_seed":tape_seed, "metrics":metrics,
            "setup":[[j["actor"],j["prompt"],j["action"]["target"]] for j in journal],
            "owns_contact_at_setup":owns_at_setup, "focal_later_settlements":settlements,
            "discounted_trades":trades, "first_point_roll":min(hitrd,default=None)}


def pair(job):
    name, rotation, domain = job
    result = {key:run_game(name, rotation, domain, key) for key in ARMS}
    a, b = (result[k] for k in ARMS)
    index = 1 + (P["focal_seat"][name] - 1) * 2
    assert a["setup"][:index] == b["setup"][:index]
    assert a["root"]["contact_vertices"] == b["root"]["contact_vertices"]
    assert a["tape_seed"] == b["tape_seed"]
    agreement = a["root"]["raw"] == b["root"]["human"]
    validate_pair(a,b,identity=agreement)
    assert (a["setup"][index] == b["setup"][index]) == agreement
    return {"name":name, "rotation":rotation, "domain":domain, **result}


def summarize(rows):
    result = {}
    for name in P["roots"]:
        cases = [c for c in rows if c["name"] == name]
        data = {arm:[c[arm] for c in cases] for arm in ARMS}
        summary = {"pairs":len(cases)}
        for arm, games in data.items():
            selected = {g["root"]["chosen"] for g in games}
            assert len(selected) == 1
            points = [g["first_point_roll"] for g in games]
            m = [g["metrics"]["published"] for g in games]
            hits = [v for v in points if v is not None]
            summary[arm] = {
                "chosen_road":selected.pop(), "wins":sum(g["won"] for g in games),
                "point_by_32":sum(roll is not None and roll <= 32 for roll in points),
                "point_unbuilt":sum(roll is None for roll in points),
                "first_point_roll_mean_capped_32":mean(32 if roll is None else min(32,roll) for roll in points),
                "median_first_point_among_builders":median(hits) if hits else None,
                "contact_settled_games":sum(bool(i["contact_settled_by_roll"]) for i in m),
                "contact_by_vertex":{str(v):sum(v in i["contact_settled_by_roll"] for i in m) for v in m[0]["contacts"]},
                "harbor_owned_games":sum(bool(i["target_harbors_acquired"]) for i in m),
                "eligible_use_games":sum(i["eligible_trades"]>0 for i in m),
                "attributable_use_games":sum(i["attributable_trades"]>0 for i in m),
                "attributable_use_trades":sum(i["attributable_trades"] for i in m),
            }
        changes = [int(c["human"]["won"]) - int(c["raw"]["won"]) for c in cases]
        summary.update(win_gains=changes.count(1),win_losses=changes.count(-1),
                       shared_rolls=sum(min(len(c[a]["rolls"]) for a in ARMS) for c in cases),
                       raw_road_latency_median_ms=median(c["raw"]["root"]["raw_ms"] for c in cases))
        result[name] = summary
    return result


def run(role):
    folder = HERE / role
    folder.mkdir(exist_ok=False)
    case_dir = folder / "cases"
    case_dir.mkdir()
    domains = [P["smoke_domain"]] if role == "smoke" else P["evaluation_domains"]
    rotations = [0] if role == "smoke" else range(3)
    jobs = [(name,r,d) for name in P["roots"] for r in rotations for d in domains]
    sources = source_manifest()
    write(folder/"manifest.json", {"protocol":P,"source_hashes":sources,"backend":verify_engine_installation(),"jobs":jobs})
    rows=[]
    with _single_thread_environment(), ProcessPoolExecutor(max_workers=3 if role=="smoke" else 6,
                mp_context=get_context("spawn"),initializer=_configure_worker) as pool:
        for c in pool.map(pair,jobs):
            write(case_dir/f'{c["name"]}-{c["rotation"]}-{c["domain"]}.json',c)
            rows.append(c)
    assert source_manifest() == sources
    summary = summarize(rows)
    write(folder/"summary.json",summary)
    print(json.dumps(summary,indent=2),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role",choices=("smoke","evaluation"))
    run(parser.parse_args().role)
