"""Count equal native road-award choices and observed subsequent sites in human league games."""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

from award_road import STANDARD, AwardRoadPolicy, equivalent_edges, site_options
from completed_funding import CompletedFunding

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner.public_turn_planner import _context_supported

HERE = Path(__file__).resolve().parent


def records(path):
    with gzip.open(path, "rt") as fp:
        yield from map(json.loads, fp)


def run():
    result = {}
    for split in ("development", "holdout"):
        path = HERE.parents[3] / "datasets/stac-decisions-v1" / split
        labels = {
            r["id"]: r["human_action"]
            for r in records(path / "labels.jsonl.gz")
            if r["kind"] == "ordinary"
        }
        counts = Counter()
        roots = []
        builds = []
        for row in records(path / "decisions.jsonl.gz"):
            if row["kind"] != "ordinary":
                continue
            human = labels[row["id"]]
            raw = row["observation"]["observation"]
            if human and human["kind"] == "BUILD_SETTLEMENT":
                builds.append(
                    {
                        "turn": raw["context"]["turn_number"],
                        "index": row["event_index"],
                        "seat": raw["player_id"],
                        "game": row["game_id"],
                        "site": human["target"],
                    }
                )
            if human is None or human["kind"] != "BUILD_ROAD":
                continue
            view = view_from_dict(row["observation"])
            if not _context_supported(view) or view.rules != STANDARD:
                continue
            counts["paid_human_roads"] += 1
            action = next(
                a
                for a in view.legal_actions
                if a.kind == "BUILD_ROAD" and a.target == human["target"]
            )
            choice = equivalent_edges(view, action)
            if choice is None:
                continue
            counts["claimed_award"] += 1
            length, edges = choice
            if len(edges) < 2:
                continue
            counts["equal_road_choices"] += 1
            opts = (
                site_options(view, edges)
                if view.players[view.player_id].settlements_left
                else {e: None for e in edges}
            )
            actor = AwardRoadPolicy()
            # A reconstructed actor snapshot has no previous policy memory.
            selected = actor.act(view)
            revised = CompletedFunding().act(view)
            root = actor.menus[0] if actor.menus else None
            stock_kind = "BUILD_ROAD" if root else selected.kind
            stock_edge = root["stock"] if root else selected.target
            values = {e: opts[e]["value"] if opts[e] else 0.0 for e in edges}
            best = [e for e in edges if values[e] == max(values.values())]
            plan = opts[human["target"]]
            roots.append(
                {
                    "game": row["game_id"],
                    "index": row["event_index"],
                    "turn": view.context.turn_number,
                    "seat": view.player_id,
                    "known_points": view.own_victory_points,
                    "length": length,
                    "edges": edges,
                    "human_edge": human["target"],
                    "highest_priced": best,
                    "prices": [{"edge": e, "option": opts[e]} for e in edges],
                    "human_site": plan["site"] if plan else None,
                    "stock_snapshot": [stock_kind, stock_edge],
                    "candidate_snapshot": [selected.kind, selected.target],
                    "completed_funding_snapshot": [revised.kind, revised.target],
                }
            )
            counts["human_uniquely_best"] += best == [human["target"]]
            counts["human_tied_best"] += len(best) > 1 and human["target"] in best
            counts["stock_matches_human"] += (
                stock_kind == "BUILD_ROAD" and stock_edge == human["target"]
            )
            counts["candidate_matches_human"] += selected is action
            counts["completed_funding_matches_human"] += revised is action
        for row in roots:
            future = [
                b
                for b in builds
                if b["game"] == row["game"]
                and b["seat"] == row["seat"]
                and b["index"] > row["index"]
            ]
            row["later_settlements"] = [[b["turn"], b["site"]] for b in future]
            row["named_site_seen"] = any(row["human_site"] == b["site"] for b in future)
        result[split] = {"counts": dict(counts), "roots": roots}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check"))
    args = parser.parse_args()
    result = run()
    path = HERE / "human-roads.json"
    if args.mode == "run":
        path.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(path.read_bytes())
    print({k: v["counts"] for k, v in result.items()})
