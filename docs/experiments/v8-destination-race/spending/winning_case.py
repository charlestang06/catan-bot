"""Explain the contested settlement on the only changed new spending board."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from repair import ARENA, FundedSpending

from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.road_plan_value import board_production, maritime_ratios
from colonist_rl.settlement_sites import settlement_exclusion, settlement_site_distances

HERE = Path(__file__).resolve().parent


def explain():
    row = next(
        r for r in ARENA.read_rows(HERE / "repair-screen-games.jsonl.gz") if r["board"] == 811385051
    )
    slot = {k: row[k] for k in ARENA.SLOT}
    root, focus, threat = row["root"], row["seat"], 2
    target, other = root["selected"], root["stock_site"]
    public = None
    branches = {}
    for name in ("stock", "candidate"):
        observed = []

        class Observe(ARENA.ARENA["ChanceTape"]):
            transcript = observed

            def step(self, driver, view, action):
                nonlocal public
                version = view.context.version
                if version == root["version"]:
                    board = board_production(view.board)
                    excluded = settlement_exclusion(view.board, view.buildings)
                    facts = {
                        "actors_to_act": [(focus + offset) % 4 for offset in range(1, 4)],
                        "sites": [
                            {
                                "vertex": site,
                                "production_pips": board.pips[site].tolist(),
                                "port": next(
                                    (
                                        {"ratio": p.ratio, "resource": p.resource}
                                        for p in view.board.ports
                                        if site in p.vertices
                                    ),
                                    None,
                                ),
                                "road_distances_0_or_1": {
                                    str(p.player_id): settlement_site_distances(
                                        view, p.player_id, excluded
                                    ).get(site)
                                    for p in view.players
                                },
                            }
                            for site in (target, other)
                        ],
                        "rival_hand_size": view.players[threat].resource_count,
                        "rival_belief": next(
                            (
                                {
                                    "expected": list(b.expected),
                                    "lower": list(b.lower),
                                    "upper": list(b.upper),
                                }
                                for b in view.beliefs
                                if b.player_id == threat
                            ),
                            None,
                        ),
                        "rival_ports": maritime_ratios(
                            board.ports, (b.vertex for b in view.buildings if b.owner == threat)
                        ).tolist(),
                    }
                    if public is not None:
                        assert public == facts
                    public = facts
                if (
                    view.player_id == threat
                    and view.context.turn_number == root["turn"] + 1
                    and view.context.turn_owner == threat
                ):
                    self.transcript.append(
                        {
                            "version": version,
                            "action": [action.kind, action.target],
                            "hand_before": list(view.hand),
                            "exchange": [list(action.give), list(action.receive)]
                            if action.kind == "MARITIME_TRADE"
                            else None,
                            "could_build_47": any(
                                a.kind == "BUILD_SETTLEMENT" and a.target == target
                                for a in view.legal_actions
                            ),
                        }
                    )
                return super().step(driver, view, action)

        actor = PlannerPolicy() if name == "stock" else FundedSpending()
        with patch.dict(ARENA.ARENA, {"ChanceTape": Observe}):
            raw, history, _ = ARENA.game(slot, actor, native_stock=name == "stock")
        assert ARENA.result(raw) == row[name]
        branches[name] = {
            "terminal": ARENA.result(raw),
            "rival_next_actual_actions": observed,
            "all_next_turn_events": [e for e in history if e[1] == root["turn"] + 1],
        }
    return {
        "board": slot["board"],
        "focal": focus,
        "rival": threat,
        "root": root["version"],
        "source_facts": public,
        "postgame": branches,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    r = explain()
    path = HERE / "winning-case.json"
    if args.mode == "run":
        ARENA.dump(path, r)
    else:
        assert ARENA.encode(r) == ARENA.encode(json.loads(path.read_bytes()))
    print(r["source_facts"], flush=True)


if __name__ == "__main__":
    main()
