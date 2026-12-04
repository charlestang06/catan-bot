"""Reproduce the city-versus-expansion choices and award roads in historical games."""

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import championship

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.board import RulesConfig
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import Road
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.public_turn_planner import PlannedStep, _context_supported
from colonist_rl.planner.race_to_ten import _as_intention, _PublicRace
from colonist_rl.planner.road_award_defense import _trail
from colonist_rl.settlement_sites import connectable_road_edges, settlement_exclusion

HERE = Path(__file__).resolve().parent
DATASET = HERE.parents[3] / "datasets/stac-decisions-v1"
CITY = PUBLIC_BUILD_COSTS["BUILD_CITY"]
ROAD_SITE = tuple(
    a + b
    for a, b in zip(
        PUBLIC_BUILD_COSTS["BUILD_ROAD"], PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"], strict=True
    )
)
STANDARD = RulesConfig.standard()


def sources(split):
    p = DATASET / split
    manifest = json.loads((p / "manifest.json").read_bytes())
    for name, expected in manifest["file_sha256"].items():
        assert hashlib.sha256((p / name).read_bytes()).hexdigest() == expected
    games = defaultdict(list)
    with (
        gzip.open(p / "decisions.jsonl.gz", "rt") as d,
        gzip.open(p / "labels.jsonl.gz", "rt") as l,
    ):
        for row, label in zip(map(json.loads, d), map(json.loads, l), strict=True):
            assert row["id"] == label["id"]
            if row["kind"] == "ordinary":
                games[row["game_id"]].append((row, label))
    return manifest, games


def affordable_lines(view):
    """One city's or one connector's port rates stay fixed before the final build."""
    if sum(view.hand) < sum(ROAD_SITE):
        return None
    race = _PublicRace(view)
    initial = race.initial
    if not (initial.cities_left and initial.settlements_left and initial.roads_left):
        return None
    city_pay, site_pay = race._fund(initial, CITY), race._fund(initial, ROAD_SITE)
    if city_pay is None or site_pay is None:
        return None
    shape = race._geometry(initial.buildings, initial.roads)
    unavailable = settlement_exclusion(view.board, view.buildings) | set(shape.sites)
    menu = set(view.legal_actions)

    def purchased(pay, builds):
        steps = pay + builds
        if _as_intention(steps[0]) not in menu:
            return None
        end = race._play(initial, race.holder, steps)
        if end is None:
            return None
        state, holder = end
        last = builds[-1]
        expected = 2 if last.kind == "BUILD_CITY" else 1
        if not any(
            b.vertex == last.target and b.owner == race.actor and b.level == expected
            for b in state.buildings
        ):
            # Earning ten points on the connecting road ends play before the settlement.
            return None
        return race.points(state, holder) - view.own_victory_points

    cities = [v for v in shape.cities if purchased(city_pay, (PlannedStep("BUILD_CITY", v),)) == 1]
    if not cities:
        return None
    sites = []
    for edge in shape.edges:
        for site in view.board.edges[edge]:
            if site in unavailable:
                continue
            gain = purchased(
                site_pay, (PlannedStep("BUILD_ROAD", edge), PlannedStep("BUILD_SETTLEMENT", site))
            )
            if gain is not None:
                sites.append([edge, site, gain])
    if sites:
        vertices = set(cities) | {site for _, site, _ in sites}
        pips = [
            [vertex, sum(6 - abs(7 - n) for n, _ in race.yields[vertex])]
            for vertex in sorted(vertices)
        ]
        return {
            "cities": cities,
            "road_sites_and_gain": sites,
            "city_exchanges": len(city_pay),
            "site_exchanges": len(site_pay),
            "port_rates": race._ratios(initial.buildings),
            "bank_lower": initial.bank_lower,
            "marginal_production_pips": pips,
        }
    return None


def owner(players):
    return next((p["player_id"] for p in players if p["has_longest_road"]), None)


def legal_award_roads(view, edge):
    me = view.player_id
    own = view.players[me]
    needed = max(5, max(p.longest_road for p in view.players if p.player_id != me) + 1)
    occupied = tuple(r.edge for r in view.roads if r.owner == me)
    if not own.has_longest_road and len(occupied) + 1 < needed:
        return None
    blocked = tuple(sorted(b.vertex for b in view.buildings if b.owner != me))

    def length(edges):
        return _trail(view.board, tuple(sorted(edges)), blocked)

    extents = {
        a.target: length((*occupied, a.target))
        for a in view.legal_actions
        if a.kind == "BUILD_ROAD"
    }
    chosen = extents[edge]
    if not own.has_longest_road and chosen < needed:
        return None
    assert length(occupied) == own.longest_road
    # Compare routes with the same immediate award and the same immediate trail length.
    continuations = {}
    for alternative, new_length in extents.items():
        if new_length != chosen:
            continue
        more = 0
        if own.roads_left > 1:
            placed = (*view.roads, Road(alternative, me))
            for next_edge in connectable_road_edges(view.board, view.buildings, placed, me):
                more += length((*occupied, alternative, next_edge)) > new_length
        continuations[alternative] = more
    return {
        "already_holder": own.has_longest_road,
        "roads_left_before": own.roads_left,
        "old_length": own.longest_road,
        "new_length": chosen,
        "best_current_length": max(extents.values()),
        "human_edge": edge,
        "next_extensions": sorted(continuations.items()),
    }


def observed_purchase(records, start, case):
    row, _ = records[start]
    v = row["observation"]["observation"]
    turn, seat = v["context"]["turn_number"], v["player_id"]
    paid_edges = set()
    purchases = []
    choice = None
    prefix = []
    for d, label in records[start:]:
        s = d["observation"]["observation"]
        if s["context"]["turn_number"] != turn:
            break
        if s["player_id"] != seat:
            continue
        act = label["human_action"]
        kind = act["kind"] if act is not None else label["human_action_kind"]
        target = act["target"] if act is not None else None
        player = s["players"][seat]
        prefix.append(
            {
                "index": d["event_index"],
                "kind": kind,
                "target": target,
                "verified_native_action": act is not None,
                "free_roads_before": s["context"]["free_roads"],
                "public_points_before": player["victory_points"],
                "trail_before": player["longest_road"],
                "road_holder_before": owner(s["players"]),
            }
        )
        if kind == "BUILD_ROAD" and not s["context"]["free_roads"]:
            paid_edges.add(target)
        elif kind == "BUILD_CITY" and target in case["cities"]:
            purchases.append("city")
        elif kind == "BUILD_SETTLEMENT":
            matched = any(
                e in paid_edges and site == target for e, site, _ in case["road_sites_and_gain"]
            )
            purchases.append("exact_road_then_site" if matched else "other_settlement")
    if purchases:
        choice = purchases[0]
    elif (
        any(not step["verified_native_action"] for step in prefix)
        or prefix[-1]["kind"] != "END_TURN"
    ):
        choice = "unresolved"
    else:
        choice = "neither"
    return choice, prefix


def league(split):
    manifest, games = sources(split)
    counts, purchases, roads = Counter(), [], []
    for game_id, records in games.items():
        used = set()
        latest = [d["observation"]["observation"] for d, _ in records]
        for i, (row, label) in enumerate(records):
            raw = latest[i]
            if not (raw["context"]["kind"] == "PLAY_TURN" and raw["context"]["has_rolled"]):
                continue
            view = view_from_dict(row["observation"])
            if view.rules != STANDARD or not _context_supported(view):
                continue
            seat, turn = view.player_id, view.context.turn_number
            human = label["human_action"]
            if human:
                assert human in raw["legal_actions"]
            counts["observed_rolled_menus"] += 1
            info = {
                "game": game_id,
                "turn": turn,
                "seat": seat,
                "index": row["event_index"],
                "version": view.context.version,
                "strict": row["strict_public_prefix"],
            }
            plans = affordable_lines(view)
            if plans:
                counts["menus_with_both_purchases"] += 1
                if (turn, seat) not in used:
                    used.add((turn, seat))
                    case = {
                        **info,
                        "hand": list(view.hand),
                        "own_points": view.own_victory_points,
                        **plans,
                    }
                    incumbent = PlannerPolicy().act(view)
                    assert incumbent in view.legal_actions
                    case["stock_snapshot"] = {
                        "kind": incumbent.kind,
                        "target": incumbent.target,
                        "give": incumbent.give,
                        "receive": incumbent.receive,
                    }
                    choice, actions = observed_purchase(records, i, case)
                    case.update(choice=choice, observed_actions=actions)
                    purchases.append(case)
                    counts["turns_with_both_purchases"] += 1
                    counts["turn_choice_" + choice] += 1
                    counts["strict_turns_with_both_purchases"] += bool(row["strict_public_prefix"])
            if not human or human["kind"] != "BUILD_ROAD":
                continue
            counts["observed_paid_roads"] += 1
            chosen = legal_award_roads(view, human["target"])
            if chosen is None:
                continue
            counts["roads_as_holder" if chosen["already_holder"] else "roads_claiming_award"] += 1
            next_frames = latest[i + 1 :]
            receipt = next(
                (f for f in next_frames if f["context"]["version"] == view.context.version + 1),
                None,
            )
            if receipt:
                assert owner(receipt["players"]) == seat
                assert receipt["players"][seat]["longest_road"] == chosen["new_length"]
            lost = next((n for n, f in enumerate(next_frames) if owner(f["players"]) != seat), None)
            recovered = (
                None
                if lost is None
                else next(
                    (
                        f["context"]["turn_number"]
                        for f in next_frames[lost + 1 :]
                        if owner(f["players"]) == seat
                    ),
                    None,
                )
            )
            roads.append(
                {
                    **info,
                    **chosen,
                    "verified_next_snapshot": bool(receipt),
                    "first_observed_loss_turn": None
                    if lost is None
                    else next_frames[lost]["context"]["turn_number"],
                    "first_observed_recovery_turn": recovered,
                }
            )
    for already in (False, True):
        subset = [r for r in roads if r["already_holder"] == already]
        prefix = "holder_" if already else "claim_"
        for r in subset:
            options = dict(r["next_extensions"])
            if len(options) < 2:
                continue
            counts[prefix + "multiple_equal_edges"] += 1
            if len(set(options.values())) == 1:
                continue
            counts[prefix + "unequal_next_extensions"] += 1
            counts[prefix + "human_maximized_extensions"] += options[r["human_edge"]] == max(
                options.values()
            )
    counts["games_with_both_purchases"] = len({r["game"] for r in purchases})
    counts["games"] = len(games)
    return {
        "source_sha256": manifest["file_sha256"],
        "counts": dict(counts),
        "purchases": purchases,
        "roads": roads,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check"))
    args = parser.parse_args()
    data = {split: league(split) for split in ("development", "holdout")}
    data["championship"] = championship.report()
    relative_inputs = (
        "src/colonist_rl/planner/race_to_ten.py",
        "src/colonist_rl/planner/public_turn_planner.py",
        "src/colonist_rl/planner/road_award_defense.py",
        "src/colonist_rl/planner/opening_portfolios.py",
        "src/colonist_rl/settlement_sites.py",
        "src/colonist_rl/planner/policy.py",
        "src/colonist_rl/adapters/observation_io.py",
    )
    data["public_projection_sources"] = {
        name: hashlib.sha256((HERE.parents[3] / name).read_bytes()).hexdigest()
        for name in relative_inputs
    }
    path = HERE / "decisions.json"
    encoded = json.dumps(data, indent=2) + "\n"
    if args.mode == "run":
        path.write_text(encoded)
    else:
        assert path.read_text() == encoded
    print({key: item["counts"] for key, item in data.items() if "counts" in item})


if __name__ == "__main__":
    main()
