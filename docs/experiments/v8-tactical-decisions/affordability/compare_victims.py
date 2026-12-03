"""Compare victim rankings on the recorded finite-bank payment diagnostic."""

import argparse
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def summarize(rows):
    methods = ("indifferent", "one_sample", "uniform", "weighted")
    count = varied = boards = 0
    differing_weighted_leaders = 0
    errors = []
    for row in rows:
        groups = defaultdict(list)
        for obs in row["observations"]:
            if obs["kind"] == "theft":
                groups[obs["version"]].append(obs)
        board = []
        for choices in groups.values():
            if len(choices) < 2:
                continue
            assert len({x["victim"] for x in choices}) == len(choices)
            count += 1
            truth = np.array([x["truth"]["breaks_payment"] for x in choices])
            varied += np.ptp(truth) > 1e-10
            scores = np.array(
                [
                    [0.0 for _ in choices],
                    [x["prediction"]["one_sample_breaks_payment"] for x in choices],
                    [x["prediction"]["uniform"]["breaks_payment"] for x in choices],
                    [x["prediction"]["belief"]["breaks_payment"] for x in choices],
                ]
            )
            leaders = np.isclose(scores, scores.max(axis=1)[:, None], rtol=0, atol=1e-10)
            differing_weighted_leaders += not np.array_equal(leaders[-2], leaders[-1])
            # Tied predictions give each tied victim equal chance of being selected.
            board.append([truth.max() - truth[mask].mean() for mask in leaders])
        if board:
            boards += 1
            errors.append(np.mean(board, axis=0))
    per_game = np.array(errors)
    delta = per_game[:, -1] - per_game[:, -2]
    boot = np.random.default_rng(811335).choice(delta, (16000, len(delta))).mean(axis=1)
    return {
        "boards": boards,
        "menus_with_multiple_victims": count,
        "menus_with_unequal_true_disruption": int(varied),
        "menus_where_belief_changes_best_victim_set": differing_weighted_leaders,
        "board_mean_disruption_probability_forgone": dict(
            zip(methods, per_game.mean(axis=0), strict=True)
        ),
        "weighted_minus_uniform_95": np.quantile(boot, [0.025, 0.975]).tolist(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check"))
    args = parser.parse_args()
    raw = gzip.decompress((HERE / "boards.jsonl.gz").read_bytes())
    result = summarize(list(map(json.loads, raw.splitlines())))
    result["source_sha256"] = hashlib.sha256(raw).hexdigest()
    path = HERE / "victim-rankings.json"
    if args.mode == "run":
        path.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(path.read_bytes())
    print(result)


if __name__ == "__main__":
    main()
