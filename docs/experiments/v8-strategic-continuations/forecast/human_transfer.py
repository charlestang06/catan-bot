"""Score frozen rival forecasts on chronological STAC end-turn observations."""

import argparse
import gzip
import hashlib
import json
import runpy
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner.monopoly_policy import _unseen_development
from colonist_rl.race_ssl import post_roll_decision, public_forecast_view

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[3] / "datasets"
VIEWS = DATA / "stac-decisions-v1"
TRAJECTORIES = DATA / "stac-gameplay-v1"
CAPTURE = runpy.run_path(str(HERE / "capture.py"))
SCORE = runpy.run_path(str(HERE / "score.py"))
SPLITS = ("development", "holdout")
# Original championship score / unplayed-card lookup, frozen before applying it to STAC.
# Rows cap visible VP at nine; columns cap the count at three.
CHAMPIONSHIP = np.array(
    [
        (0.5, 0.5, 0.5, 0.5),
        (0.5, 0.5, 0.5, 0.5),
        (
            2.5786088920749034e-06,
            1.0875002718750679e-05,
            3.811429524285952e-05,
            0.00010816218920270946,
        ),
        (
            6.028854095702029e-06,
            1.2378688849277084e-05,
            3.4500603760565806e-05,
            6.291286568103177e-05,
        ),
        (
            9.908053265694356e-06,
            1.4764942121426884e-05,
            2.8686173264486518e-05,
            3.650967506389193e-05,
        ),
        (0.00047798671993563114, 0.0005979520143508483, 0.012736554814553056, 0.04815399779120997),
        (0.0027412587412587413, 0.017837014470677835, 0.06518582541054452, 0.09383253914227366),
        (0.02311379097093383, 0.024662206480388298, 0.11210487625581966, 0.14873805439843174),
        (0.05573663624511082, 0.23974358974358975, 0.2823639774859287, 0.1625874125874126),
        (0.2690909090909091, 0.3724137931034483, 0.26666666666666666, 0.3),
    ]
)


def read(path):
    with gzip.open(path) as f:
        yield from map(json.loads, f)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_games(manifests):
    sql_ids = {r["wire_archive_id"]: r["game_id"] for r in read(TRAJECTORIES / "games.jsonl.gz")}
    states = {
        (r["game_id"], r["state_id"]): r for r in read(TRAJECTORIES / "public-states.jsonl.gz")
    }
    actions = defaultdict(list)
    for row in read(TRAJECTORIES / "actions.jsonl.gz"):
        actions[row["game_id"]].append(row)
    result = {}
    for split in SPLITS:
        for game in manifests[split]["games"]:
            name = game["game_id"]
            gid = sql_ids[name]
            events = actions[gid]
            (win,) = [a for a in events if a["kind"] == "win_marker"]
            assert win is events[-1] and len(events) == game["source_action_count"]
            last = states[gid, win["after_state_id"]]
            winner = last["source_current_seat"]
            assert (
                last["phase"] == 1000
                and states[gid, win["before_state_id"]]["source_current_seat"] == winner
            )
            assert (
                last["players"][winner][0] == winner
                and last["players"][winner][1] + last["players"][winner][3] >= 10
            )
            turns = {}
            for event in events:
                if (
                    event["kind"] != "turn_boundary"
                    or not event["before_present"]
                    or not event["after_present"]
                ):
                    continue
                before, after = (
                    states[gid, event[k]] for k in ("before_state_id", "after_state_id")
                )
                if after["phase"] != 15:
                    continue
                actor = before["source_current_seat"]
                assert after["source_current_seat"] == (actor + 1) % 4
                turns[event["action_id"]] = (actor, event["before_state_id"])
            assert list(turns) == sorted(turns)
            seats = [p[0] for p in turns.values()]
            assert seats[0] == game["source_starting_seat"] and all(
                b == (a + 1) % 4 for a, b in pairwise(seats)
            )
            assert winner == (seats[-1] + 1) % 4
            start_seat = game["source_starting_seat"]
            labels = {}
            for ordinal, (action, (actor, before)) in enumerate(turns.items()):
                later_ends = len(turns) - ordinal - 1
                offset = (winner - actor) % 4
                if later_ends < 3:
                    assert offset == later_ends + 1
                labels[action] = (
                    (actor - start_seat) % 4,
                    before,
                    offset if later_ends < 3 else 0,
                    states[gid, before]["players"],
                )
            result[name] = {
                "id": gid,
                "source_turns": len(turns),
                "source_winner": winner,
                "native_winner": (winner - start_seat) % 4,
                "source_start_seat": start_seat,
                "native_stop": game["native_stop_reason"],
                "public_terminal_points": last["players"][winner][1],
                "terminal_unplayed": last["players"][winner][3],
                "terminal_marker": win["action_id"],
                "labels": labels,
            }
    return result


def summarize(x, y, groups, pred, per_game):
    outcomes = np.array(y)
    peak = x[:, :, 0].max(axis=1)
    result = {}
    for name, p in pred.items():
        losses = SCORE["losses"](p, outcomes, groups, len(per_game))
        cal = {}
        for name_bucket, mask in (
            ("0_to_6", peak < 7),
            ("7", peak == 7),
            ("8", peak == 8),
            ("9_plus", peak >= 9),
        ):
            cal[name_bucket] = {
                "turns": int(mask.sum()),
                "rival_wins": int((outcomes[mask] > 0).sum()),
                "average_predicted": float((1 - p[mask, 0]).mean()) if mask.any() else None,
            }
        result[name] = {
            "game_mean_logloss": float(losses[:, 0].mean()),
            "game_mean_brier_any_rival": float(losses[:, 1].mean()),
            "winning_rival_credit": SCORE["rank_credit"](p[:, 1:], outcomes),
            "calibration": cal,
            "per_game_losses": {g: v.tolist() for g, v in zip(per_game, losses, strict=True)},
        }
    return result


def partition(split, manifest, source, models):
    paths = {name: VIEWS / split / (name + ".jsonl.gz") for name in ("decisions", "labels")}
    for path in paths.values():
        assert sha(path) == manifest["file_sha256"][path.name]
    labels = {r["id"]: r for r in read(paths["labels"])}
    names = [r["game_id"] for r in manifest["games"]]
    x, y, geometry, groups = [], [], [], []
    coverage = {}
    seen = defaultdict(set)
    for name in names:
        g = source[name]
        coverage[name] = {k: v for k, v in g.items() if k != "labels"}
        coverage[name].update(
            native_end_views=0,
            by_native_seat=[0] * 4,
            winning_windows_by_seat=[0] * 4,
            strict_prefix_views=0,
            normalized_robber_views=0,
        )
    for row in read(paths["decisions"]):
        choice = labels[row["id"]]
        if row["kind"] != "ordinary" or choice["human_action_kind"] != "END_TURN":
            continue
        name, action = row["game_id"], row["sql_action"]
        g = source[name]
        assert action not in seen[name]
        seen[name].add(action)
        focal, before, outcome, public_seats = g["labels"][action]
        assert before == row["source_before_state"]
        view = public_forecast_view(view_from_dict(row["observation"]))
        assert view.player_id == focal and post_roll_decision(view)
        assert view.rules.victory_points == 10
        for (
            seat,
            public_vp,
            resources,
            dev,
            knights,
            army,
            road,
            roads,
            settlements,
            cities,
        ) in public_seats:
            player = view.players[(seat - g["source_start_seat"]) % 4]
            assert (
                player.victory_points,
                player.resource_count,
                player.played_knights,
                player.has_largest_army,
                player.has_longest_road,
                player.roads_left,
                player.settlements_left,
                player.cities_left,
            ) == (public_vp, resources, knights, army, road, roads, settlements, cities)
            assert dev is None or dev == player.development_count
        # The outcome stays in a separately joined list and never enters these three feature rows.
        unseen = _unseen_development(view)
        rivals = [view.players[(focal + d) % 4] for d in (1, 2, 3)]
        assert all(r.player_id == (focal + j) % 4 for j, r in enumerate(rivals, 1))
        features, h = zip(
            *(CAPTURE["public_rival"](view, r, j, unseen) for j, r in enumerate(rivals, 1)),
            strict=True,
        )
        x.append(features)
        geometry.append(h)
        y.append(outcome)
        groups.append(names.index(name))
        c = coverage[name]
        c["native_end_views"] += 1
        c["strict_prefix_views"] += int(row["strict_public_prefix"])
        c["normalized_robber_views"] += int(row["after_implicit_robber"])
        c["by_native_seat"][focal] += 1
        c["winning_windows_by_seat"][focal] += int(outcome > 0)
    for name, c in coverage.items():
        full = source[name]["labels"]
        withheld = set(full) - seen[name]
        assert sorted(seen[name]) == list(full)[: len(seen[name])]
        c["source_ends_without_native_view"] = len(withheld)
        c["positive_windows_without_view"] = sum(full[k][2] > 0 for k in withheld)
        assert c["source_turns"] == c["native_end_views"] + len(withheld)
        assert sum(c["winning_windows_by_seat"]) + c["positive_windows_without_view"] == 3
        if c["native_stop"] == "terminal":
            assert not withheld
    x = np.array(x)
    y = np.array(y)
    geometry = np.array(geometry)
    groups = np.array(groups)
    predictions = {name: SCORE["fitted"](models[name], x, name) for name in SCORE["NAMES"]}
    vp = np.minimum(x[:, :, 0].astype(int), 9)
    dev = np.minimum(x[:, :, 1].astype(int), 3)
    predictions["championship"] = SCORE["joint"](CHAMPIONSHIP[vp, dev])
    predictions["dice_geometry"] = SCORE["joint"](geometry)
    summary = summarize(x, y, groups, predictions, names)
    return {
        "games": coverage,
        "source_end_turns": sum(g["source_turns"] for g in coverage.values()),
        "scored_end_views": len(y),
        "missing_outcomes_for_scored_views": 0,
        "rival_win_windows": int((y > 0).sum()),
        "distinct_game_wins_represented_by_positive_windows": sum(
            sum(c["winning_windows_by_seat"]) > 0 for c in coverage.values()
        ),
        "strict_prefix_views": sum(c["strict_prefix_views"] for c in coverage.values()),
        "outside_strict_prefix_views": sum(
            c["native_end_views"] - c["strict_prefix_views"] for c in coverage.values()
        ),
        "top_visible_credit": SCORE["rank_credit"](x[:, :, 0], y),
        "models": summary,
    }


def evaluate():
    model_path = HERE / "results.json"
    models = json.loads(model_path.read_bytes())["models"]
    assert set(models) == set(SCORE["NAMES"])
    manifests = {s: json.loads((VIEWS / s / "manifest.json").read_bytes()) for s in SPLITS}
    source = source_games(manifests)
    assert len(source) == 12
    sources = [
        model_path,
        HERE / "capture.py",
        HERE / "score.py",
        HERE.parents[1] / "v8-mid-late-priorities/transfer.py",
        HERE.parents[1] / "v8-mid-late-priorities/championship/audit.py",
        HERE.parents[1] / "tournament-replays-2026-12-02/data/champs-s35-d1.jsonl.gz",
        VIEWS / "split.json",
        *(TRAJECTORIES / (f + ".jsonl.gz") for f in ("games", "actions", "public-states")),
        *(VIEWS / s / "manifest.json" for s in SPLITS),
    ]
    return {
        "source_sha256": {str(p.relative_to(HERE.parents[3])): sha(p) for p in sources},
        "splits": {s: partition(s, manifests[s], source, models) for s in SPLITS},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check"))
    opts = parser.parse_args()
    output = evaluate()
    target = HERE / "human-transfer.json"
    if opts.mode == "run":
        target.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n")
    else:
        assert json.loads(target.read_bytes()) == output
    for key, d in output["splits"].items():
        print(
            key,
            d["source_end_turns"],
            d["scored_end_views"],
            d["rival_win_windows"],
            {
                m: [
                    round(v["game_mean_logloss"], 5),
                    round(v["game_mean_brier_any_rival"], 5),
                    v["winning_rival_credit"],
                ]
                for m, v in d["models"].items()
            },
        )
