"""Replay the fifth-candidate arms from observed first-pick menus on two human boards."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import hashlib
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path
import sys

import colonist_rl

HERE = Path(__file__).resolve().parent
REPO = Path(colonist_rl.__file__).resolve().parents[2]
HUMAN = REPO / "docs/experiments/competitive-opening-2026-12-02"
for folder in (HUMAN / "hybrid", HUMAN / "d1", HUMAN / "replay-fork", HUMAN):
    sys.path.insert(0, str(folder))

from audit import add_ports, board_from_rows
from audit_brazil_final import board_and_sites
from replay import CaioPrefix, implant
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import new_match


def read(path):
    return json.loads(path.read_text())


def case_info(name):
    if name.startswith("d1-"):
        fixture = read(HUMAN / "d1/replay.json")
        journal = read(HUMAN / "d1/result.json")["picks"]
        board = add_ports(board_from_rows(fixture["rows"]), fixture["ports"])
        i = int(name.split("-")[1]) - 1
        prefix = [(r["seat"] - 1, r["vertex"], r["road_edge"]) for r in journal[:i]]
        return board, i, prefix, journal[i]["legal_vertices"], journal[i]["vertex"]
    board, picks = board_and_sites()
    first = int(name.split("-")[1])
    prefix = [(0, site, edge) for site, edge in picks[0] if site == first]
    assert len(prefix) == 1
    audit = read(HUMAN / "brazil-2024-final-audit.json")
    row = next(r for r in audit["conditional_roots"] if r["caio_first_vertex"] == first
               and r["felipe_settlement_number"] == 1)
    return board, 1, prefix, row["legal_settlement_vertices"], row["chosen_vertex"]


def first_driver(name, seed, seat, table):
    board, expected_seat, prefix, _, _ = case_info(name)
    assert seat == expected_seat and table == "hybrid"
    driver = new_match(seed, seat, table)
    implant(driver.env, board)
    for player, site, edge in prefix:
        driver.policies[player] = CaioPrefix(driver.policies[player], site, edge)
    return driver


def run_cell(job):
    from harness import simulate_assignment

    name, seed, domain = job
    _, seat, prefix, menu, human = case_info(name)
    case = simulate_assignment(seed, seat, domain, make_driver=partial(first_driver, name))
    root = case["root"]
    view = root.get("observation", root)
    assert sorted(a["target"] for a in view["legal_actions"]) == sorted(menu)
    assert sorted((b["owner"], b["vertex"]) for b in view["buildings"]) == sorted(
        (player, site) for player, site, _ in prefix)
    assert sorted((r["owner"], r["edge"]) for r in view["roads"]) == sorted(
        (player, edge) for player, _, edge in prefix)
    case.update(human_site=human, historical_prefix=name, domain=domain)
    return case


def summarize(rows):
    out = {}
    for name in sorted({c["historical_prefix"] for c in rows}):
        cases = [c for c in rows if c["historical_prefix"] == name]
        choice = cases[0]["selection"]
        human = cases[0]["human_site"]
        for c in cases:
            assert c["selection"]["slate4"] == choice["slate4"]
            assert c["selection"]["arms"] == choice["arms"]
            assert c["selection"]["recipe_extra"] == choice["recipe_extra"]
            assert c["selection"]["fallback_extra"] == choice["fallback_extra"]
        out[name] = {
            "pairs": len(cases), "human": human, "original_four": choice["slate4"],
            "generic_fifth": choice["recipe_extra"], "fallback_fifth": choice["fallback_extra"],
            "nominal_selections": choice["arms"],
            "wins": {arm: sum(c["outcomes"][c["arms"][arm]["branch"]]["won"] for c in cases)
                     for arm in choice["arms"]},
        }
    return out


def run(output, workers):
    spec = read(HERE / "protocol.json")["tournament"]
    jobs = list(product(spec["roots"], spec["initial_seeds"], spec["domains"]))
    output.mkdir(exist_ok=False)
    (output / "cases").mkdir()
    files = [HERE / f for f in ("fallback.py", "harness.py", "protocol.json", "tournament.py")]
    files += [HUMAN / f for f in ("audit_brazil_final.py", "brazil-2024-final.json",
                                   "brazil-2024-final-audit.json", "d1/audit.py", "d1/replay.json",
                                   "d1/result.json", "replay-fork/replay.py")]
    def hashes():
        return {str(f.relative_to(HUMAN) if f.is_relative_to(HUMAN) else f.name):
                hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
    before = hashes()
    (output / "manifest.json").write_text(json.dumps({"spec": spec, "jobs": jobs, "sha256": before},
                                                     indent=2) + "\n")
    cases = []
    with _single_thread_environment(), ProcessPoolExecutor(
            max_workers=workers, mp_context=get_context("spawn"), initializer=_configure_worker) as pool:
        for c in pool.map(run_cell, jobs):
            fname = f'{c["historical_prefix"]}-{c["board"]}-{c["domain"]}.json'
            (output / "cases" / fname).write_text(json.dumps(c, separators=(",", ":")) + "\n")
            cases.append(c)
    assert hashes() == before
    (output / "summary.json").write_text(json.dumps(summarize(cases), indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    run(args.output, args.workers)
