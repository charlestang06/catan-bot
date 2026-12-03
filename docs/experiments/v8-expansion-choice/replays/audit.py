"""Summarize public championship sequences and exact STAC road and purchase decisions."""

import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import Action, Road
from colonist_rl.planner import PlannerPolicy
from colonist_rl.settlement_sites import connected_settlement_sites

ROOT = Path(__file__).resolve().parents[4]
ROAD, SETTLE, CITY, CARD = "BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"
EXAMPLE = "s2-league3-game1"


def rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        yield from map(json.loads, stream)


def championship():
    archive = ROOT / "docs/experiments/tournament-replays-2026-12-02/data/champs-s35-d1.jsonl.gz"
    games = rows(archive)
    catalog = next(games)
    counts, next_build = Counter(), Counter()
    examples, delayed_games, seen = {}, set(), set()
    for game in games:
        game_id = game["id"]
        assert game_id not in seen
        seen.add(game_id)
        events = game["events"]
        start = next(i for i, event in enumerate(events) if event[0] == "roll")
        purchases = defaultdict(list)
        for index, event in enumerate(events[start:], start):
            if event[0] in ("buy_dev", "build"):
                action = "card" if event[0] == "buy_dev" else event[2]
                assert action in ("road", "settlement", "city", "card") and event[1] in range(1, 5)
                purchases[event[1]].append((index, action))
        for seat in range(1, 5):
            actions = [action for _, action in purchases[seat]]
            if "road" not in actions:
                counts["no_road"] += 1
                continue
            counts["post_setup_road"] += 1
            after = actions[actions.index("road") + 1 :]
            next_build[after[0] if after else "none"] += 1
            if "settlement" in after:
                counts["subsequent_settlement"] += 1
                if set(after[: after.index("settlement")]) & {"city", "card"}:
                    counts["intervening_city_or_card"] += 1
                    delayed_games.add(game_id)
        if game_id in ("-Nrm7BoVvcNpjphoWSgU", "-NqZljzUaXdlPB6EkQu9"):
            examples[game_id] = {
                "scores": game["scoresBySeat"],
                "winner_seat": game["winner"],
                "first_four_builds_or_cards": purchases[game["winner"]][:4],
            }
    assert seen == {game["id"] for game in catalog["games"]}
    return {
        "games": len(seen),
        "seats": 4 * len(seen),
        "counts": counts,
        "next_after_first_road": next_build,
        "games_with_an_intervening_purchase": len(delayed_games),
        "examples": examples,
    }


def can_pay_both(hand, first, second):
    costs = zip(hand, PUBLIC_BUILD_COSTS[first], PUBLIC_BUILD_COSTS[second], strict=True)
    return all(h >= a + b for h, a, b in costs)


def league(split):
    folder = ROOT / "datasets/stac-decisions-v1" / split
    project_counts, next_paid, card_choices, city_choices = (
        Counter(),
        Counter(),
        Counter(),
        Counter(),
    )
    city_exclusive = labeled = 0
    cannot_buy_both = Counter()
    games, roads, examples = defaultdict(list), [], []
    eligible_turns = set()
    for row, label in zip(
        rows(folder / "decisions.jsonl.gz"), rows(folder / "labels.jsonl.gz"), strict=True
    ):
        assert row["id"] == label["id"]
        if row["kind"] != "ordinary":
            continue
        view = view_from_dict(row["observation"])
        game, seat = row["game_id"], view.player_id
        action = Action(**label["human_action"]) if label["human_action"] else None
        if action is not None:
            assert action in view.legal_actions
            labeled += 1
        ctx = view.context
        paid_menu = (
            ctx.kind == "PLAY_TURN"
            and ctx.turn_owner == seat
            and ctx.has_rolled
            and not ctx.free_roads
        )
        paid = (
            action if paid_menu and action and action.kind in (ROAD, SETTLE, CITY, CARD) else None
        )
        ownership = {(b.vertex, b.owner) for b in view.buildings}
        games[game].append((seat, paid, ownership))
        if not (paid_menu and action):
            continue
        legal = {a.kind for a in view.legal_actions}
        if SETTLE in legal and CITY in legal:
            city_choices[action.kind] += 1
            eligible_turns.add((game, seat, ctx.turn_number))
            city_exclusive += not can_pay_both(view.hand, SETTLE, CITY)
        if SETTLE in legal and CARD in legal:
            card_choices[action.kind] += 1
            if not can_pay_both(view.hand, SETTLE, CARD):
                cannot_buy_both[action.kind] += 1
        if action.kind == ROAD:
            project_counts["paid_roads"] += 1
            before = connected_settlement_sites(view.board, view.buildings, view.roads, seat)
            after = connected_settlement_sites(
                view.board, view.buildings, (*view.roads, Road(action.target, seat)), seat
            )
            newly_connected = set(after) - set(before)
            if len(newly_connected) == 1:
                roads.append((game, len(games[game]), seat, newly_connected.pop()))
        if game == EXAMPLE and row["event_index"] in (116, 117, 129):
            answer = PlannerPolicy().act(view)
            examples.append(
                {
                    "id": row["id"],
                    "turn": ctx.turn_number,
                    "seat": seat,
                    "public_prefix_strict": row["strict_public_prefix"],
                    "human": [action.kind, action.target],
                    "v8_fresh": [answer.kind, answer.target],
                    "legal_point_or_card": [
                        [a.kind, a.target]
                        for a in view.legal_actions
                        if a.kind in (SETTLE, CITY, CARD)
                    ],
                    "port_at_site_50": [
                        [p.ratio, p.resource] for p in view.board.ports if 50 in p.vertices
                    ],
                }
            )

    for game, index, seat, site in roads:
        later = games[game][index:]
        next_action = next((a for owner, a, _ in later if owner == seat and a is not None), None)
        reached = any(
            (site, seat) in buildings
            or (
                owner == seat
                and action is not None
                and action.kind == SETTLE
                and action.target == site
            )
            for owner, action, buildings in later
        )
        project_counts["unique_new_site"] += 1
        project_counts["site_acquired_in_visible_prefix"] += reached
        kind = next_action.kind if next_action else "none"
        if kind == SETTLE:
            kind = "target" if next_action.target == site else "different_site"
        next_paid[kind] += 1
        if kind in (CARD, CITY):
            project_counts["city_or_card_next"] += 1
            project_counts["site_acquired_after_city_or_card"] += reached

    return {
        "games": len(games),
        "labeled_ordinary": labeled,
        "roads": project_counts,
        "next_verified_paid": next_paid,
        "settlement_and_card_legal": card_choices,
        "direct_hand_cannot_buy_both": cannot_buy_both,
        "settlement_and_city_legal": city_choices,
        "direct_hand_cannot_buy_city_and_settlement": city_exclusive,
        "distinct_city_or_site_turns": len(eligible_turns),
        "example": examples,
    }


if __name__ == "__main__":
    result = {
        "championship": championship(),
        "league": {split: league(split) for split in ("development", "holdout")},
    }
    print(json.dumps(result, sort_keys=True, indent=2))
