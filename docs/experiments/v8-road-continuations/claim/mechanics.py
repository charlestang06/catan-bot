"""Check the human four-road purchase and count available archived menus."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from claim import ClaimPlanner, find_claim

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.public_turn_planner import PlannedStep, _context_supported
from colonist_rl.planner.race_to_ten import _PublicRace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def check_human(menus):
    crop = {r["event_index"]: (r, l) for r, l in menus}
    steps = []
    for idx in range(249, 256):
        row, label = crop[idx]
        view = view_from_dict(row["observation"])
        action = label["human_action"]
        assert action is not None and action in row["observation"]["observation"]["legal_actions"]
        assert view.context.turn_number == 71 and view.player_id == 1 and _context_supported(view)
        own = view.players[view.player_id]
        steps.append(
            {
                "index": idx,
                "kind": action["kind"],
                "edge": action["target"],
                "give": action["give"],
                "receive": action["receive"],
                "hand": view.hand,
                "trail": own.longest_road,
                "points": view.own_victory_points,
                "free_roads": view.context.free_roads,
                "award": own.has_longest_road,
            }
        )
    assert [(s["kind"], s["edge"]) for s in steps] == [
        ("BUILD_ROAD", 4),
        ("BUILD_ROAD", 5),
        ("BUILD_ROAD", 0),
        ("BUILD_ROAD", 10),
        ("MARITIME_TRADE", None),
        ("BUILD_ROAD", 6),
        ("END_TURN", None),
    ]
    assert [s["trail"] for s in steps] == [3, 4, 5, 6, 7, 7, 8] and [
        s["points"] for s in steps
    ] == [7, 7, 7, 7, 9, 9, 9]
    assert (
        all(not s["free_roads"] for s in steps)
        and [s["award"] for s in steps] == [False] * 4 + [True] * 3
    )
    initial = view_from_dict(crop[249][0]["observation"])
    race = _PublicRace(initial)
    status, route, nodes = find_claim(initial)
    assert status == "proved" and len(route) == 4
    projected = {}
    for name, edges in (("human", [s["edge"] for s in steps[:4]]), ("search", route)):
        final = race._play(
            race.initial, race.holder, tuple(PlannedStep("BUILD_ROAD", edge) for edge in edges)
        )
        assert (
            final
            and final[1] == initial.player_id
            and race.points(*final) == 9
            and final[0].hand == tuple(steps[4]["hand"])
        )
        projected[name] = {"edges": edges, "points": 9, "hand_after": final[0].hand}
    policy = ClaimPlanner()
    move = policy.act(initial)
    assert not policy.decisions and move.kind == "PLAY_KNIGHT_CARD"
    return {
        "game": "s2-league1-game1",
        "seat": initial.player_id,
        "turn": initial.context.turn_number,
        "native_purchases": steps,
        "checked_routes": projected,
        "explored_edge_sets": nodes,
        "snapshot_action": move.kind,
        "stock_decision_guards": dict(policy.stats),
    }


def winning_league_case(menus):
    assert [r["event_index"] for r, _ in menus] == [257, 258, 259]
    view = view_from_dict(menus[0][0]["observation"])
    path = [label["human_action"]["target"] for _, label in menus]
    assert path == [26, 22, 36]
    status, route, _ = find_claim(view)
    race = _PublicRace(view)
    projections = {}
    for name, edges in (("human", path), ("search", route)):
        final = race._play(
            race.initial, race.holder, tuple(PlannedStep("BUILD_ROAD", e) for e in edges)
        )
        assert final and final[1] == view.player_id
        projections[name] = {
            "edges": edges,
            "points_after": race.points(*final),
            "hand_after": final[0].hand,
        }
    assert status == "proved" and len(route) == len(path) == 3
    assert projections["human"]["points_after"] == projections["search"]["points_after"] == 10
    decisions = []
    carried = ClaimPlanner()
    for row, label in menus:
        state = view_from_dict(row["observation"])
        assert (
            not state.context.free_roads
            and label["human_action"] in row["observation"]["observation"]["legal_actions"]
        )
        actor = ClaimPlanner()
        result = actor.act(state)
        carried_move = carried.act(state)
        if row["event_index"] < 259:
            assert carried_move.target == label["human_action"]["target"]
        decisions.append(
            {
                "index": row["event_index"],
                "own_points_before": state.own_victory_points,
                "hand_before": state.hand,
                "human_edge": label["human_action"]["target"],
                "snapshot_action": [result.kind, result.target],
                "stock_from_first_decision": [carried_move.kind, carried_move.target],
                "stock_certified": carried._finisher.certified_action is carried_move,
                "guard": dict(actor.stats),
            }
        )

    # Exercise the opt-in execution path using the same verified actor views.
    # Stock already certifies the win in this game. Replace its moves by a legal
    # pass until a one-action win exists, then let it take that winning edge.
    def pass_without_immediate_win(_, v):
        return immediate_win_action(v) or next(a for a in v.legal_actions if a.kind == "END_TURN")

    with patch.object(PlannerPolicy, "act", pass_without_immediate_win):
        control = ClaimPlanner()
        controlled_path = []
        for row, label in menus:
            state = view_from_dict(row["observation"])
            action = control.act(state)
            assert action in state.legal_actions and action.kind == "BUILD_ROAD"
            controlled_path.append(action.target)
            if row["event_index"] < 259:
                assert action.target == label["human_action"]["target"]
        assert len(control.decisions) == 1 and not control.remaining
    projected = race._play(
        race.initial, race.holder, tuple(PlannedStep("BUILD_ROAD", e) for e in controlled_path)
    )
    assert projected and race.points(*projected) == 10
    actual_path = [r["stock_from_first_decision"][1] for r in decisions]
    actual = race._play(
        race.initial, race.holder, tuple(PlannedStep("BUILD_ROAD", e) for e in actual_path)
    )
    assert actual and race.points(*actual) == 10 and actual[1] == view.player_id
    return {
        "game": menus[0][0]["game_id"],
        "turn": view.context.turn_number,
        "seat": view.player_id,
        "terminal_source": True,
        "ordinary_pass_control": {
            "actual_purchases": controlled_path,
            "reached": race.points(*projected),
            "intervened": len(control.decisions),
        },
        "snapshots": decisions,
        "checked_routes": projections,
    }


def leagues():
    out = {}
    example = None
    final_case = None
    for split in ("development", "holdout"):
        p = ROOT / "datasets/stac-decisions-v1" / split
        bounds = json.loads((p / "manifest.json").read_bytes())
        assert all(
            hashlib.sha256((p / name).read_bytes()).hexdigest() == digest
            for name, digest in bounds["file_sha256"].items()
        )
        counts = Counter()
        roots = []
        case = []
        winning = []
        with (
            gzip.open(p / "decisions.jsonl.gz", "rt") as a,
            gzip.open(p / "labels.jsonl.gz", "rt") as b,
        ):
            for row, label in zip(map(json.loads, a), map(json.loads, b), strict=True):
                assert row["id"] == label["id"]
                if row["kind"] != "ordinary":
                    continue
                if row["game_id"] == "s2-league1-game1" and 249 <= row["event_index"] <= 255:
                    case.append((row, label))
                if row["game_id"] == "s2-leagueM-game2" and 257 <= row["event_index"] <= 259:
                    winning.append((row, label))
                raw = row["observation"]["observation"]
                if label["phase"] != "normal":
                    continue
                counts["normal_snapshots"] += 1
                if min(raw["hand"][:2]) < 3:
                    continue
                view = view_from_dict(row["observation"])
                if (
                    view.own_victory_points < 6
                    or view.players[view.player_id].has_longest_road
                    or view.players[view.player_id].roads_left < 3
                    or not _context_supported(view)
                ):
                    continue
                counts["raw_pair_roots"] += 1
                status, path, nodes = find_claim(view)
                counts["search_" + status] += 1
                if status != "proved":
                    continue
                policy = ClaimPlanner()
                move = policy.act(view)
                roots.append(
                    {
                        "id": row["id"],
                        "turn": view.context.turn_number,
                        "seat": view.player_id,
                        "human": label["human_action_kind"],
                        "stock_or_candidate": [move.kind, move.target],
                        "changed": bool(policy.decisions),
                        "shortest": path,
                        "nodes": nodes,
                        "guards": dict(policy.stats),
                        "strict_public_prefix": row["strict_public_prefix"],
                    }
                )
        out[split] = {"counts": dict(counts), "proven": roots}
        if case:
            example = check_human(case)
        if winning:
            assert any(
                g["game_id"] == "s2-leagueM-game2" and g["native_stop_reason"] == "terminal"
                for g in bounds["games"]
            )
            final_case = winning_league_case(winning)
    assert final_case is not None
    assert example is not None
    return {
        "league_counts": out,
        "human_example": example,
        "winning_three_road_example": final_case,
    }


def archive():
    old = HERE.parents[1] / "v8-tactical-decisions/roads"
    sources = {}
    for fname in ("screen-games.jsonl.gz", "funding-independent-games.jsonl.gz"):
        path = old / fname
        with gzip.open(path, "rt") as fp:
            rows = list(map(json.loads, fp))
        menus = [m for r in rows for m in r["menus"]]
        assert all(
            m["stock"] in m["equal_roads"] and len(m["equal_roads"]) >= 2 and m["length"] >= 5
            for m in menus
        )
        sources[fname] = {
            "boards": len(rows),
            "boards_with_menus": sum(bool(r["menus"]) for r in rows),
            "observed_equal_award_roots": len(menus),
            "require_at_least_three": 0,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    return sources


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("run", "check"))
    mode = cli.parse_args().mode
    pin = json.loads((HERE / "freeze.json").read_bytes())
    assert (
        hashlib.sha256((HERE / "claim.py").read_bytes()).hexdigest()
        == pin["inputs"]["study"]["claim.py"]
    )
    data = {**leagues(), "previous_road_roots": archive()}
    txt = json.dumps(data, indent=2) + "\n"
    path = HERE / "mechanics.json"
    if mode == "run":
        path.write_text(txt)
    else:
        assert txt == path.read_text()
    print(
        {k: v["counts"] for k, v in data["league_counts"].items()},
        data["human_example"]["checked_routes"],
    )


if __name__ == "__main__":
    main()
