"""Measure grant-only changes in roll-16 funding on the primary seat-four panel."""
import hashlib
import json
from pathlib import Path
from statistics import mean

import numpy as np

from colonist_rl.contracts import RESOURCES
from fallback import EXPANSION, _ROLL_PATHS, _buy_expansion


HERE = Path(__file__).resolve().parent


def tile_grant(board, site):
    return np.array([sum(t["resource"] == r and site in vertices and t["number"] != 0
                         for t, vertices in zip(board["tiles"], board["tile_vertices"], strict=True))
                     for r in RESOURCES])


def funding(income, grant, ratios):
    hand = income + grant
    surplus = np.maximum(hand - EXPANSION, 0)
    missing = np.maximum(EXPANSION - hand, 0).sum(axis=1)
    affordable = (surplus // ratios).sum(axis=1) >= missing
    assert np.array_equal(affordable, _buy_expansion(hand, ratios)[0])
    return int(affordable.sum())


def audit(row):
    assert row["seat"] == 3
    arm = row["arms"]["fallback5"]
    first, second = arm["nominal_pair"]
    executed = arm["pair"]
    assert sorted(executed) == sorted([first, second])
    assert (dict(zip(arm["nominal_pair"], arm["nominal_roads"], strict=True))
            == dict(zip(executed, arm["roads"], strict=True)))
    view = row["root"]["observation"]
    board = view["board"]
    candidate = row["selection"]["candidates"][str(first)]
    assert candidate["road"] == arm["nominal_roads"][0]
    assert candidate["return_counts"] == {str(second): len(_ROLL_PATHS)}
    production = np.zeros((13, len(RESOURCES)), dtype=int)
    for tile, vertices in zip(board["tiles"], board["tile_vertices"], strict=True):
        if tile["number"]:
            contacts = len(set(executed).intersection(vertices))
            production[tile["number"], RESOURCES.index(tile["resource"])] += contacts
    income = production[_ROLL_PATHS[:, :16]].sum(axis=1)
    ratios = np.full(len(RESOURCES), 4)
    for port in board["ports"]:
        if set(executed).intersection(port["vertices"]):
            resource = slice(None) if port["resource"] is None else RESOURCES.index(port["resource"])
            ratios[resource] = np.minimum(ratios[resource], port["ratio"])

    nominal = tile_grant(board, second) + view["hand"]
    actual = np.array(arm["grant"])
    assert np.array_equal(actual, tile_grant(board, executed[1]) + view["hand"])
    before, after = (funding(income, g, ratios) for g in (nominal, actual))
    # Seat four has no intervening pick, so its simulated return is constant.
    # Any surviving named site's nominal funding weight must factor exactly.
    for target in candidate["targets"]:
        assert np.isclose(target["funded_and_survives"],
                          target["survival"] * before / len(_ROLL_PATHS))
    return {
        "board": row["board"], "nominal_pair": [first, second], "executed_pair": executed,
        "nominal_first_attached_road": candidate["road"], "reordered": executed != [first, second],
        "different_grant": not np.array_equal(nominal, actual),
        "nominal_grant": nominal.tolist(), "executed_grant": actual.tolist(),
        "pre_expansion_exchange_rates": ratios.tolist(),
        "nominal_funded_tapes": before, "executed_funded_tapes": after,
        "probability_difference": (after - before) / len(_ROLL_PATHS),
    }


def describe(rows):
    diffs = [r["probability_difference"] for r in rows]
    return {
        "boards": len(rows), "funding_up": sum(d > 0 for d in diffs),
        "funding_down": sum(d < 0 for d in diffs), "funding_equal": sum(d == 0 for d in diffs),
        "nominal_mean_probability": mean(r["nominal_funded_tapes"] for r in rows) / len(_ROLL_PATHS),
        "executed_mean_probability": mean(r["executed_funded_tapes"] for r in rows) / len(_ROLL_PATHS),
        "mean_absolute_probability_difference": mean(abs(d) for d in diffs),
        "mean_signed_probability_difference": mean(diffs),
    }


if __name__ == "__main__":
    boards = json.loads((HERE / "protocol.json").read_text())["fresh_boards"]
    rows = [audit(json.loads((HERE / "fresh/cases" / f"{board}-4.json").read_text()))
            for board in boards]
    assert len(rows) == len(set(boards)) == 32
    report = {
        "scope": "Fresh fallback5 seat-four selections. Condition on the verified physical pair and its first attached road. Compare affordability by roll 16 before other spending, reaching the target or acquiring any new port.",
        "arm": "fallback5", "comparator": "executed grant minus nominal grant",
        "resource_order": list(RESOURCES), "package": EXPANSION.tolist(),
        "common_dice_tapes_per_board": len(_ROLL_PATHS),
        "first_roads_matching_attached_road": len(rows), "nominal_returns_matching_execution_pair": len(rows),
        "reordered": sum(r["reordered"] for r in rows),
        "changed_grants": sum(r["different_grant"] for r in rows), "all_boards": describe(rows),
        "reordered_boards": describe([r for r in rows if r["reordered"]]), "cases": rows,
        "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in (Path(__file__), HERE / "fallback.py", HERE / "protocol.json")},
    }
    (HERE / "seat4-grants.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    for key in ("all_boards", "reordered_boards"):
        print(key, report[key])
