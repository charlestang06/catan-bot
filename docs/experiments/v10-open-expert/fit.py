"""Fit a paired opening score from published game outcomes, with a layout-disjoint audit."""

import gzip
import hashlib
import itertools
import json
import tarfile
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np

from colonist_rl.planner.opening_position_value import FEATURE_NAMES
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.planner.v10_open_expert import FEATURES, pair_features
from colonist_rl.simulator import corrected_game

ROOT = Path(__file__).resolve().parents[1]
RIDGE = 0.06


def lines(path):
    with gzip.open(path) as stream:
        yield from map(json.loads, stream)


@lru_cache(maxsize=8)
def layout(seed):
    return corrected_game().reset(seed).board


def stored_features(features):
    x = dict(zip(FEATURE_NAMES, features, strict=True))
    x["gross_pips"] = sum(x[r + "_pips"] for r in ("wood", "brick", "sheep", "wheat", "ore"))
    return np.array([x[k] for k in FEATURES])


def load():
    rows = []
    paired = []
    v8 = ROOT / "v8-ssl-scale"
    games = {r["board"]: r for r in lines(v8 / "games.jsonl.gz")}
    for setup in lines(v8 / "setups.jsonl.gz"):
        game = games[setup["board"]]
        for seat, x in setup["opening"].items():
            rows.append(
                (
                    setup["board"],
                    "v8-" + game["field"],
                    stored_features(x),
                    int(seat) == game["final_class"],
                )
            )
    # Focal stock V9 and alternate mid-game policies have the same opening.
    # Aggregate shared observations within each board and role (normally two runs).
    v9 = ROOT / "v9-planner-release" / "results"
    grouped = defaultdict(list)
    for name in ("confirm-robber-games", "confirm-value-games", "combined-games"):
        for game in lines(v9 / (name + ".jsonl.gz")):
            if game["truncated"] or game["winner"] is None:
                continue
            key = game["seed"], game["field"], game["seat"], tuple(game["initial_sites"])
            grouped[key].append(game["winner"] == game["seat"])
    for (board, field, _, sites), wins in grouped.items():
        rows.append((board, "v9-" + field, pair_features(layout(board), *sites), np.mean(wins)))

    # In these archives alternative openings have the same board, focal seat, opponents
    # and continuation policy. One example per distinct pair of sites in each assignment.
    assignments = defaultdict(dict)
    hexn = ROOT / "hexn-reproduction"
    for name in (
        "opening-repair-match.json",
        "opening-repair-confirmation.json",
        "opening-ssl-ablation-fresh.json",
        "opening-ssl-180/gameplay.json",
        "opening-ssl-180/replication.json",
    ):
        for game in json.loads((hexn / name).read_text())["assignments"]:
            board, seat = game["board"], game.get("focal", game.get("seat"))
            for outcome in game.values():
                if not isinstance(outcome, dict) or "sites" not in outcome:
                    continue
                sites = tuple(outcome["sites"])
                assert len(sites) == 2 and outcome["winner"] in range(4)
                if "resource_cards_per_36" in outcome:
                    pips = board_production(layout(board)).pips[list(sites)].sum(axis=0)
                    np.testing.assert_array_equal(pips, outcome["resource_cards_per_36"])
                assignments[board, seat, "hexn", game["chance_tape_seed"]][sites] = int(
                    outcome["winner"] == seat
                )
    with tarfile.open(ROOT / "fifth-opening-candidate" / "cases.tar.gz") as source:
        for member in source:
            if not member.isfile():
                continue
            game = json.load(source.extractfile(member))
            board, seat = game["board"], game["seat"]
            for candidate in game["arms"].values():
                sites = tuple(candidate["pair"])
                win = game["outcomes"][candidate["branch"]]["won"]
                assignments[board, seat, "fifth", game["chance_seed"]][sites] = int(win)
    for (board, _, _, _), outcomes in sorted(assignments.items()):
        features = {s: pair_features(layout(board), *s) for s in outcomes}
        # Keep the effective weight of one board/seat independent of number of distinct arms.
        choices = list(itertools.combinations(outcomes, 2))
        for s, t in choices:
            paired.append(
                (board, features[s] - features[t], outcomes[s] - outcomes[t], 1 / len(choices))
            )
    return rows, paired


def holdout(board):
    return int.from_bytes(hashlib.sha256(str(board).encode()).digest()[:4], "big") % 5 == 0


def fit(rows, pairs):
    groups = defaultdict(list)
    for _, group, x, y in rows:
        groups[group].append((x, y))
    xys = []
    for entries in groups.values():
        array = np.stack([x for x, _ in entries])
        wins = np.array([y for _, y in entries], float)
        xys.extend(zip(array - array.mean(0), wins - wins.mean(), strict=True))
    x, y = map(np.asarray, zip(*xys, strict=True))
    scale = x.std(0).clip(0.08)
    x = x / scale
    z = np.stack([p[1] for p in pairs]) / scale
    delta = np.array([p[2] for p in pairs])
    weights = np.array([p[3] for p in pairs])
    # Pair differences get half the fit weight; group-centered observed games get the rest.
    cov = x.T @ x / len(x) + (z.T * weights) @ z / weights.sum()
    rhs = x.T @ y / len(y) + z.T @ (weights * delta) / weights.sum()
    return np.linalg.solve(cov + RIDGE * np.eye(len(scale)), rhs) / scale


def diagnostics(rows, pairs, coefficients):
    ties = correct = incorrect = 0
    for _, x, d, _ in pairs:
        if not d:
            continue
        prediction = x @ coefficients
        if abs(prediction) < 1e-10:
            ties += 1
        elif d * prediction > 0:
            correct += 1
        else:
            incorrect += 1
    by_group = defaultdict(list)
    for _, group, x, y in rows:
        by_group[group].append((x @ coefficients, y))
    errors = []
    constant = []
    for group in by_group.values():
        score, observed = map(np.asarray, zip(*group, strict=True))
        centered = score - score.mean()
        y = observed - observed.mean()
        errors.extend((centered - y) ** 2)
        constant.extend(y**2)
    return {
        "observations": len(rows),
        "mean_centered_squared_error": round(float(np.mean(errors)), 6),
        "group_centered_constant_error": round(float(np.mean(constant)), 6),
        "discordant_comparisons_correct": correct,
        "incorrect": incorrect,
        "tied_score": ties,
    }


def main():
    rows, pairs = load()
    train = [r for r in rows if not holdout(r[0])]
    train_pairs = [r for r in pairs if not holdout(r[0])]
    weights = fit(train, train_pairs)
    print(
        json.dumps(
            {
                "features": FEATURES,
                "coefficients": weights.round(9).tolist(),
                "train_boards": len({r[0] for r in train + train_pairs}),
                "audit_boards": len({r[0] for r in rows + pairs if holdout(r[0])}),
                "development": diagnostics(train, train_pairs, weights),
                "holdout": diagnostics(
                    [r for r in rows if holdout(r[0])], [r for r in pairs if holdout(r[0])], weights
                ),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
