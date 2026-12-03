"""Inspect recorded human city upgrades on the exact native STAC action menu."""

import gzip
import json
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import Action

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[3] / "datasets" / "stac-decisions-v1"


def site_production(view, vertex):
    tiles = []
    for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True):
        if vertex in vertices and tile.resource != "DESERT":
            tiles.append(
                {
                    "resource": tile.resource,
                    "number": tile.number,
                    "pips": 6 - abs(7 - tile.number),
                    "blocked_now": tile.id == view.robber_tile,
                }
            )
    return {
        "vertex": vertex,
        "pips": sum(tile["pips"] for tile in tiles),
        "live_pips": sum(tile["pips"] for tile in tiles if not tile["blocked_now"]),
        "tiles": tiles,
    }


def cases():
    rows = []
    for split in ("development", "holdout"):
        with (
            gzip.open(DATA / split / "decisions.jsonl.gz", "rt") as observations,
            gzip.open(DATA / split / "labels.jsonl.gz", "rt") as labels,
        ):
            for obs, label in zip(
                map(json.loads, observations), map(json.loads, labels), strict=True
            ):
                assert obs["id"] == label["id"]
                if obs["kind"] != "ordinary" or label["phase"] != "normal":
                    continue
                if label["human_action_kind"] != "BUILD_CITY":
                    continue
                view = view_from_dict(obs["observation"])
                ctx = view.context
                if ctx.kind != "PLAY_TURN" or not ctx.has_rolled or ctx.free_roads:
                    continue
                assert ctx.actor == view.player_id == ctx.turn_owner
                human = Action(**label["human_action"])
                assert human in view.legal_actions and label["target_evidence"] == "SQL_piece_diff"
                own = next(p for p in view.players if p.player_id == view.player_id)
                rivals = [p for p in view.players if p.player_id != view.player_id]
                highest_rival = max(p.victory_points for p in rivals)
                if (
                    not 4 <= view.own_victory_points <= 6
                    or highest_rival > 8
                    or own.cities_left < 2
                ):
                    continue
                sites = [a.target for a in view.legal_actions if a.kind == "BUILD_CITY"]
                if len(sites) < 2:
                    continue
                homes = {
                    b.vertex for b in view.buildings if b.owner == view.player_id and b.level == 1
                }
                assert homes == set(sites)
                choices = [site_production(view, vertex) for vertex in sites]
                chosen = next(c for c in choices if c["vertex"] == human.target)
                max_pips = max(c["pips"] for c in choices)
                rows.append(
                    {
                        "id": obs["id"],
                        "game": obs["game_id"],
                        "event_index": obs["event_index"],
                        "split": split,
                        "seat": view.player_id,
                        "turn": ctx.turn_number,
                        "own_points": view.own_victory_points,
                        "highest_visible_rival_points": highest_rival,
                        "first_city_owned": not any(
                            b.owner == view.player_id and b.level == 2 for b in view.buildings
                        ),
                        "strict_public_prefix": obs["strict_public_prefix"],
                        "chosen_vertex": human.target,
                        "top_raw_pips": chosen["pips"] == max_pips,
                        "tie_at_top_raw": sum(c["pips"] == max_pips for c in choices) > 1,
                        "top_live_pips": chosen["live_pips"]
                        == max(c["live_pips"] for c in choices),
                        "sites": choices,
                    }
                )
    return rows


def summarize(rows):
    return {
        "decisions": len(rows),
        "games": len({row["game"] for row in rows}),
        "game_seats": len({(row["game"], row["seat"]) for row in rows}),
        "chosen_among_max_raw_pips": sum(row["top_raw_pips"] for row in rows),
        "raw_pips_tied_at_top": sum(row["tie_at_top_raw"] for row in rows),
        "chosen_among_max_currently_unblocked_pips": sum(row["top_live_pips"] for row in rows),
        "strict_public_prefix": sum(row["strict_public_prefix"] for row in rows),
    }


def main():
    rows = cases()
    first = {}
    for row in sorted(rows, key=lambda r: r["event_index"]):
        first.setdefault((row["game"], row["seat"]), row["id"])
    first_ids = set(first.values())
    for row in rows:
        row["first_qualifying_human_upgrade_for_seat"] = row["id"] in first_ids
    result = {}
    for scope, selected in (
        ("first_qualifying_human_upgrade_per_game_seat", [r for r in rows if r["id"] in first_ids]),
        ("all_qualifying_human_upgrades", rows),
        ("only_players_first_city_owned", [r for r in rows if r["first_city_owned"]]),
    ):
        result[scope] = {
            split: summarize([r for r in selected if split == "all" or r["split"] == split])
            for split in ("all", "development", "holdout")
        }
    (HERE / "result.json").write_text(
        json.dumps({"summary": result, "cases": rows}, indent=2) + "\n"
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
