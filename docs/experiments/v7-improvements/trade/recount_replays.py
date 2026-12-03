"""Count when the first completed domestic exchange occurs within recorded D1 turns."""

import gzip
import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCHIVE = "docs/experiments/tournament-replays-2026-12-02/data/champs-s35-d1.jsonl.gz"
SOURCE = f"94384e81:{ARCHIVE}"
EXPECTED = "e2ce4791ebd62a1995c6adf2a604f6154313bffcd2d47bb452416681e4de11b2"


def analyze_turn(
    game_id, turn, owner, events, pre_roll_road_building, counts, before, positions, handoffs
):
    seen_first, played_roads = False, pre_roll_road_building
    definite, possible, first_moves = [], [], None
    for i, e in enumerate(events):
        kind = e[0]
        if kind in ("build", "play_dev", "buy_dev"):
            assert e[1] == owner
        if kind == "play_dev" and e[2] == "road_building":
            played_roads = True
        if kind == "trade" and e[2] != "bank":
            _, left, right, give, get = e
            assert owner in (left, right)
            paid, received = (give, get) if owner == left else (get, give)
            narrow = len(paid) <= 2 and len(received) == 1 and not set(paid) & set(received)
            counts["domestic_deals"] += 1
            if not seen_first:
                first_moves = list(definite)
                counts["turns_with_completed_domestic"] += 1
                counts["first_inside_stock_price"] += narrow
                counts["known_material_before_first_completed_domestic"] += bool(definite)
                counts["possible_material_before_first_completed_domestic"] += bool(possible)
                positions[str(len(definite))] += 1
                if len(definite) > 1:
                    counts["multiple_known_material_and_first_inside_stock_price"] += narrow
                if definite:
                    before[definite[-1]] += 1
                    counts["known_material_and_first_inside_stock_price"] += narrow
                seen_first = True
            continue
        material = None
        if kind == "trade":
            assert e[1] == owner and e[2] == "bank"
            material = "bank_or_port"
        elif kind == "buy_dev":
            material = "buy_development_card"
        elif kind == "play_dev" and e[2] in ("year_of_plenty", "monopoly") or kind == "build":
            material = e[2]
        if material is None:
            continue
        if seen_first:
            if first_moves and "road" in first_moves and material in ("settlement", "city"):
                counts["road_then_first_deal_then_point_build_turns"] += 1
                if len(handoffs) < 3:
                    handoffs.append(
                        {
                            "game_id": game_id,
                            "roll_number": turn,
                            "owner": owner,
                            "events": [
                                x
                                for x in events
                                if x[0] in ("build", "buy_dev", "play_dev", "trade")
                            ],
                        }
                    )
                first_moves = None
            continue
        possible.append(material)
        if material != "road" or not played_roads:
            definite.append(material)


def main():
    raw = gzip.decompress(subprocess.check_output(["git", "show", SOURCE]))
    assert hashlib.sha256(raw).hexdigest() == EXPECTED
    header, *games = map(json.loads, raw.splitlines())
    assert {g["id"] for g in header["games"]} == {g["id"] for g in games} and len(games) == 105
    counts, before, positions, examples = Counter(), Counter(), Counter(), []
    for g in games:
        owner, pending, turn, pre_roll_rb = None, [], 0, False
        for e in [*g["events"], ["eof"]]:
            if e[0] == "roll":
                assert owner is None
                owner = e[1]
                turn += 1
                counts["rolled_turns"] += 1
            elif e[0] in ("end", "eof"):
                if owner is not None:
                    analyze_turn(
                        g["id"],
                        turn,
                        owner,
                        pending,
                        pre_roll_rb,
                        counts,
                        before,
                        positions,
                        examples,
                    )
                owner, pending, pre_roll_rb = None, [], False
            elif owner is not None:
                pending.append(e)
            elif e[0] == "play_dev" and e[2] == "road_building":
                pre_roll_rb = True
    assert counts["domestic_deals"] == 1366
    out = {
        "archive": SOURCE,
        "source_sha256": EXPECTED,
        "games": len(games),
        "counts": counts,
        "number_of_known_material_actions_before_first_domestic": positions,
        "last_known_material_action_before_first_domestic": before,
        "first_chronological_road_then_deal_then_point_build_examples": examples,
    }
    (HERE / "replay-timing.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
