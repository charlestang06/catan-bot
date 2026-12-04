"""Estimate how much a Monopoly would have to take in each eligible human state."""

import argparse
import json
from dataclasses import asdict, replace
from itertools import pairwise

from cards import HERE, MONOPOLY, card_choices, paid_suffix, public_bank
from human import records

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import RESOURCES
from colonist_rl.planner.race_to_ten import _PublicRace


def possibilities(view, options):
    turn = _PublicRace(view)
    base = public_bank(view, turn.initial, options)
    result = []
    for card in options:
        if card.kind != MONOPOLY:
            continue
        idx = RESOURCES.index(card.resource)
        before = view.rules.bank_resources[idx] - view.hand[idx]
        floor, cap = before - base.bank_upper[idx], before - base.bank_lower[idx]
        record = {"resource": card.resource, "minimum_haul": floor, "maximum_haul": cap}
        for amount in range(floor, cap + 1):
            hand = list(base.hand)
            hand[idx] += amount
            lo = list(base.bank_lower)
            hi = list(base.bank_upper)
            lo[idx] = hi[idx] = before - amount
            state = replace(base, hand=tuple(hand), bank_lower=tuple(lo), bank_upper=tuple(hi))
            path = paid_suffix(turn, state)
            if path:
                record.update(first_winning_haul=amount, suffix=[asdict(a) for a in path])
                break
        result.append(record)
    return result


def audit():
    base = HERE.parents[3] / "datasets/stac-decisions-v1"
    eligible = json.loads((HERE / "human-menus.json").read_bytes())["eligible"]
    ids = {r["frame"]: r for r in eligible if MONOPOLY in r["kinds"]}
    result = []
    for split in ("development", "holdout"):
        ordinary = (
            r for r in records(base / split / "decisions.jsonl.gz") if r["kind"] == "ordinary"
        )
        for row, following in pairwise(ordinary):
            if row["id"] not in ids:
                continue
            human = ids[row["id"]]["human"]
            view = view_from_dict(row["observation"])
            options = possibilities(view, card_choices(view))
            current = {
                "frame": row["id"],
                "game": row["game_id"],
                "points": view.own_victory_points,
                "human": human,
                "options": options,
            }
            if human["kind"] == MONOPOLY:
                after = view_from_dict(following["observation"])
                assert row["game_id"] == following["game_id"]
                assert (
                    after.context.version == view.context.version + 1
                    and after.player_id == view.player_id
                )
                delta = [v - u for u, v in zip(view.hand, after.hand, strict=True)]
                idx = RESOURCES.index(human["resource"])
                assert all(v == 0 for j, v in enumerate(delta) if j != idx)
                chosen = next(r for r in options if r["resource"] == human["resource"])
                assert chosen["minimum_haul"] <= delta[idx] <= chosen["maximum_haul"]
                current["actual_human_haul"] = delta[idx]
            result.append(current)
    assert len(result) == len(ids)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("op", choices=["run", "check"])
    args = parser.parse_args()
    result = audit()
    raw = json.dumps(result, indent=2) + "\n"
    output = HERE / "monopoly-thresholds.json"
    if args.op == "run":
        output.write_text(raw)
    else:
        assert raw == output.read_text()
    print(
        len(result),
        "positions",
        sum("first_winning_haul" in opt for r in result for opt in r["options"]),
        "conditional resource choices",
    )
    print(
        [
            (r["frame"], r["human"]["resource"], r["actual_human_haul"])
            for r in result
            if "actual_human_haul" in r
        ]
    )
