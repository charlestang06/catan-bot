"""Resolve the frozen race model's adjacent probability down to individual board vertices."""

import argparse
import json
from dataclasses import replace

import numpy as np
from capture import ARENA, HERE
from predictions import records
from race import _opportunities, predict

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner.road_continuation import _distances
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.settlement_sites import settlement_exclusion


def forecast_vertices(view, site):
    """Map the target and every open adjacent vertex to four absolute-seat probabilities."""
    if site in (blocked := settlement_exclusion(view.board, view.buildings)):
        raise ValueError("destination prediction requires an open settlement vertex")
    board = board_production(view.board)
    vertices = [site, *sorted(set(board.edges_by_neighbor[site]) - blocked)]
    order, opportunities = _opportunities(view)
    survival = np.ones(opportunities.shape[1])
    result = np.zeros((4, len(vertices)))
    for offset, seat in enumerate(order):
        hazards = opportunities[offset][:, vertices]
        result[seat] += (survival[:, None] * hazards).mean(axis=0)
        survival *= np.maximum(0, 1 - hazards.sum(axis=1))
    return {v: result[:, i].tolist() for i, v in enumerate(vertices)}


def top_credit(scores, true):
    if not scores:
        return 0.0
    highest = max(scores.values())
    tied = [k for k, v in scores.items() if np.isclose(v, highest, rtol=0, atol=1e-12)]
    return (1 / len(tied)) if true in tied else 0.0


def evaluate():
    games = records(HERE / "holdout.jsonl.gz")
    counts = []
    for game in games:
        me = game["seat"]
        for row in game["projects"]:
            event = row["first"]
            if (
                not event
                or event["seat"] == me
                or event["site"] == row["site"]
                or event["offset"] >= 8
            ):
                continue
            site = row["site"]
            view = view_from_dict(
                {
                    "format": "colonist-rl.observation",
                    "version": 1,
                    "observation": {**row["view"], "board": game["public_board"]},
                }
            )
            forecast = forecast_vertices(view, site)
            merged = predict(view, site)
            assert np.allclose(merged["exact"], forecast[site])
            others = [v for v in forecast if v != site]
            assert np.allclose(
                merged["adjacent"], np.asarray([forecast[v] for v in others]).sum(axis=0)
            )
            rivals = [q for q in range(4) if q != me]
            raw = {(q, v): forecast[v][q] for q in rivals for v in others}
            geography = {}
            for q in rivals:
                d = _distances(
                    replace(view, player_id=q), view.roads, min(3, view.players[q].roads_left)
                )
                for v in others:
                    geography[q, v] = (
                        -float(d.get(v, 4)) if view.players[q].settlements_left else -5.0
                    )
            vertex_raw = {v: sum(raw[q, v] for q in rivals) for v in others}
            vertex_geo = {v: max(geography[q, v] for q in rivals) for v in others}
            winner = event["seat"], event["site"]
            predicted = {
                "joint": top_credit(raw, winner),
                "vertex": top_credit(vertex_raw, winner[1]),
            }
            naive = {
                "joint": top_credit(geography, winner),
                "vertex": top_credit(vertex_geo, winner[1]),
            }
            counts.append(
                {
                    "board": game["board"],
                    "field": game["field"],
                    "turn": view.context.turn_number,
                    "target": site,
                    "owner": me,
                    "actual": event,
                    "number_of_open_neighbors": len(others),
                    "probabilities": {str(v): p for v, p in forecast.items()},
                    "structural": predicted,
                    "nearest": naive,
                }
            )
    comparable = [r for r in counts if r["number_of_open_neighbors"] > 1]
    total = {}
    for name, group in (("all", counts), ("multiple_open_neighbors", comparable)):
        total[name] = {
            "projects": len(group),
            "boards": len({r["board"] for r in group}),
            "fractional_top1_correct": {
                kind: {m: sum(r[kind][m] for r in group) for m in ("joint", "vertex")}
                for kind in ("structural", "nearest")
            },
        }
    return {"summary": total, "rival_neighbor_closures": counts}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    a = p.parse_args()
    result = evaluate()
    path = HERE / "blockers.json"
    if a.mode == "run":
        path.write_text(json.dumps(result, indent=2) + "\n")
    assert ARENA["encode"](result) == ARENA["encode"](json.loads(path.read_bytes()))
    print(result["summary"])


if __name__ == "__main__":
    main()
