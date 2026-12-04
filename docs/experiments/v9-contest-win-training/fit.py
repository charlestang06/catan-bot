"""Fit a regularized claim-versus-alternative win model from complete paired futures."""

import argparse
import base64
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from colonist_rl.planner.contest_win_value import COLUMNS, MARGIN

from colonist_rl.v9_research import check_block, digest, read

FIELDS = ("human-proxy", "all-v9")
RIDGE = 4.0


def collect(panels, cache, futures):
    samples, roots = [], []
    eligible = 0
    comparisons, types, funding = Counter(), Counter(), Counter()
    by_alternative = defaultdict(Counter)
    by_field = Counter()
    tape_counts = Counter()
    for field in FIELDS:
        panel = panels / f"development-{field}"
        manifest = read(panel / "manifest.json")
        spec = manifest["spec"]
        results = read(panel / "results.json")
        for board in spec["boards"]:
            groups = []
            for arm in ("champion", "source"):
                binding = {
                    "identity": manifest["identity"],
                    "policy": spec["arms"][arm],
                    "board": board,
                    "opponents": spec["opponent_lineup"],
                    "max_game_steps": spec["max_game_steps"],
                }
                key = results["artifacts"][f"{arm}/{board}"]
                assert digest(binding) == key
                block = read(cache / f"{key}.json")
                check_block(block, binding)
                groups.append(sorted(block["rows"], key=lambda row: row["seat"]))
            for ordinary, observed in zip(*groups, strict=True):
                assert all(
                    ordinary[k] == observed[k]
                    for k in (
                        "seat",
                        "winner",
                        "victory_points",
                        "steps",
                        "action_kind_counts",
                        "offers",
                        "settlement_claims",
                    )
                )
                assert (
                    observed["terminated"]
                    and not observed["truncated"]
                    and observed["winner"] is not None
                )
                eligible += observed["eligible_contest_turns"]
                for ref in observed["fork_roots"]:
                    path = futures / f"{board}-{ref['focal']}-{ref['version']}.json"
                    row = json.loads(path.read_text())
                    raw = gzip.decompress(base64.b85decode(ref["state"]))
                    assert row["state_sha256"] == hashlib.sha256(raw).hexdigest()
                    assert row["field"] == field and row["actor"] == ref["actor"]
                    options = row["choices"]
                    assert [
                        {k: v for k, v in c.items() if k != "outcomes"} for c in options
                    ] == ref["choices"]
                    assert options[0]["kind"] == "claim"
                    assert any(
                        o["action"] == row["stock"]
                        and o["follow"] is None
                        and o["outcomes"][0]["winner"] == observed["winner"]
                        and o["outcomes"][0]["steps"] == observed["steps"]
                        for o in options
                    )
                    funding[options[0]["action"]["kind"]] += 1
                    who = row["actor"]
                    roots.append(row)
                    by_field[field] += 1
                    for opt in options:
                        types[opt["kind"]] += 1
                        for out in opt["outcomes"]:
                            tape_counts["continuations"] += 1
                            tape_counts["unresolved"] += out["winner"] is None
                            tape_counts["unfulfilled"] += not out["follow_completed"]
                    used = []
                    for alt in options[1:]:
                        group = by_alternative[alt["kind"]]
                        group["action_lines"] += 1
                        diffs = []
                        for left, right in zip(
                            options[0]["outcomes"], alt["outcomes"], strict=True
                        ):
                            assert left["chance_seed"] == right["chance_seed"]
                            if (
                                left["winner"] is None
                                or right["winner"] is None
                                or not left["follow_completed"]
                                or not right["follow_completed"]
                            ):
                                continue
                            delta = int(left["winner"] == who) - int(right["winner"] == who)
                            diffs.append(delta)
                            comparisons[delta] += 1
                            group[
                                {
                                    -1: "claim_lost_win",
                                    0: "same_win_outcome",
                                    1: "claim_gained_win",
                                }[delta]
                            ] += 1
                        if diffs:
                            x = np.asarray(options[0]["features"]) - alt["features"]
                            used.append((x, np.mean(diffs)))
                    for x, y in used:
                        samples.append((board, x, y, 1 / len(used)))
    return (
        samples,
        roots,
        dict(
            eligible_turns=eligible,
            roots=len(roots),
            roots_by_field=by_field,
            action_lines=types,
            claim_first_actions=funding,
            win_difference_counts=comparisons,
            paired_win_outcomes_by_alternative=dict(by_alternative),
            **tape_counts,
        ),
    )


def ridge(x, y, w):
    return np.linalg.solve(x.T @ (x * w[:, None]) + np.eye(x.shape[1]) * RIDGE, x.T @ (w * y))


def fit(panels, cache, futures, checkpoint, report, evidence):
    samples, roots, stats = collect(panels, cache, futures)
    if not samples:
        raise ValueError("no completed training comparisons")
    boards, x, y, w = (np.asarray(values) for values in zip(*samples, strict=True))
    coefficients = ridge(x, y, w)
    validation = np.zeros(len(y))
    for board in np.unique(boards):
        held = boards == board
        validation[held] = x[held] @ ridge(x[~held], y[~held], w[~held])
    packet = {
        "schema": "paired-contest-win/1",
        "columns": COLUMNS,
        "weights": coefficients.tolist(),
    }
    checkpoint.write_text(json.dumps(packet, indent=2) + "\n")
    stats.update(
        paired_action_comparisons=len(y),
        development_boards=sorted(map(int, np.unique(boards))),
        ridge=RIDGE,
        switch_margin=MARGIN,
        oof_weighted_rmse=float(np.sqrt(np.average((validation - y) ** 2, weights=w))),
        zero_difference_rmse=float(np.sqrt(np.average(y * y, weights=w))),
        weights_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
    )
    report.write_text(json.dumps(stats, indent=2) + "\n")
    with evidence.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as f:
        for row in roots:
            f.write((json.dumps(row, separators=(",", ":")) + "\n").encode())
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("panels", "cache", "futures", "checkpoint", "report", "evidence"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    fit(args.panels, args.cache, args.futures, args.checkpoint, args.report, args.evidence)
