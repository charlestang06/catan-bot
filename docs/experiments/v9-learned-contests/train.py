"""Fit a regularized site-denial model on archived STAC public rounds."""

import gzip
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from colonist_rl.board import RulesConfig
from colonist_rl.contracts import ZERO, Building, DecisionContext, Observation, PublicPlayer, Road
from colonist_rl.planner.contested_sites import COLUMNS, contests
from colonist_rl.planner.road_plan_value import board_production

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DATA = ROOT / "datasets/stac-gameplay-v1"
CHECKPOINT = ROOT / "src/colonist_rl/planner/contested_site_weights.json"
sys.path.insert(0, str(HERE.parent / "second-tournament-replay"))
from stac_board import decode_board


def rows(name):
    with gzip.open(DATA / (name + ".jsonl.gz"), "rt") as source:
        return [json.loads(line) for line in source]


def public_view(state, board, nodes, edges):
    actor = state["source_current_seat"]
    pieces = state["pieces"]
    return Observation(
        actor,
        board,
        RulesConfig(),
        DecisionContext("PLAY_TURN", actor, actor, state["state_id"]),
        tuple(
            PublicPlayer(p[0], p[1], p[2], 0, roads_left=p[7], settlements_left=p[8])
            for p in state["players"]
        ),
        ZERO,
        ZERO,
        tuple(Building(nodes[v], who, k) for k, v, who in pieces if k),
        tuple(Road(edges[e], who) for k, e, who in pieces if not k),
        0,
        (),
    )


def examples():
    states = {(s["game_id"], s["state_id"]): s for s in rows("public-states")}
    actions = defaultdict(list)
    for action in rows("actions"):
        actions[action["game_id"]].append(action)
    data, censor = [], Counter()
    for game in rows("games"):
        gid = game["game_id"]
        board, nodes, edges, _ = decode_board(
            game["hex_layout"], game["number_layout"], numbers="dice"
        )
        layout = board_production(board)
        # Each eligible focal pass ends at the next regular turn start for the
        # same seat, or at a recorded terminal state. Censor gaps and incomplete tails.
        pending = {}
        for a in sorted(actions[gid], key=lambda x: x["action_id"]):
            if not (a["before_present"] and a["after_present"]):
                censor["missing_transition"] += len(pending)
                pending.clear()
                continue
            before, after = (states[gid, a[k]] for k in ("before_state_id", "after_state_id"))
            boundary = (
                a["kind"] == "turn_boundary"
                and after["phase"] == 15
                and before["source_current_seat"] != after["source_current_seat"]
            )
            terminal = after["phase"] == 1000
            if boundary:
                seat = before["source_current_seat"]
                if seat in pending:
                    raise ValueError("overlapping pass from the same seat")
                view = public_view(before, board, nodes, edges)
                occupied = {b.vertex for b in view.buildings}
                pending[seat] = (contests(view), occupied)
            returns = (
                list(pending) if terminal else [after["source_current_seat"]] if boundary else []
            )
            for seat in returns:
                if seat not in pending:
                    continue
                candidates, occupied = pending.pop(seat)
                added = {
                    nodes[v] for k, v, owner in after["pieces"] if k and owner != seat
                } - occupied
                for c in candidates:
                    denied = c.site in added or bool(
                        added.intersection(layout.edges_by_neighbor[c.site])
                    )
                    data.append((gid, c.features, int(denied)))
        censor["unfinished"] += len(pending)
    return data, dict(censor)


def fit(x, y):
    # Ridge logistic regression, unpenalized intercept. No balancing or oversampling.
    x = np.column_stack([np.ones(len(y)), x])
    w = np.zeros(x.shape[1])
    penalty = np.diag([0, *([3.0] * (x.shape[1] - 1))])
    for _ in range(80):
        p = 1 / (1 + np.exp(-(x @ w)))
        delta = np.linalg.solve(
            x.T @ (x * (p * (1 - p))[:, None]) + penalty, x.T @ (p - y) + penalty @ w
        )
        w -= delta
        if max(abs(delta)) < 1e-9:
            break
    return w


def main():
    data, censored = examples()
    train, held = (
        [row for row in data if (row[0] % 5 == 0) == holdout] for holdout in (False, True)
    )
    x, y = np.asarray([r[1] for r in train]), np.asarray([r[2] for r in train])
    w = fit(x, y)
    threshold = max(0.06, 2 * y.mean())
    packet = {
        "schema": "stac-round-denial/1",
        "columns": COLUMNS,
        "intercept": w[0],
        "weights": w[1:].tolist(),
        "action_threshold": threshold,
    }
    CHECKPOINT.write_text(json.dumps(packet, indent=2) + "\n")
    metrics = {}
    for name, split in (("fit", train), ("held_out", held)):
        x = np.asarray([r[1] for r in split])
        y_split = np.asarray([r[2] for r in split])
        p = 1 / (1 + np.exp(-(x @ w[1:] + w[0])))
        flagged = p >= threshold
        metrics[name] = {
            "games": sorted({r[0] for r in split}),
            "windows": len(split),
            "denials": int(y_split.sum()),
            "mean_risk": p.mean(),
            "brier": np.mean((p - y_split) ** 2),
            "constant_brier": np.mean((y.mean() - y_split) ** 2),
            "flagged": int(flagged.sum()),
            "flagged_denials": int(y_split[flagged].sum()),
        }
        if name == "held_out":
            # Keep repeated observations and overlapping sites from a game together.
            game_ids = np.asarray([row[0] for row in split])
            diffs = (p - y_split) ** 2 - (y.mean() - y_split) ** 2
            groups = [diffs[game_ids == gid] for gid in sorted(set(game_ids))]
            draws = np.random.default_rng(483291).integers(len(groups), size=(20000, len(groups)))
            sums = np.asarray([g.sum() for g in groups])
            counts = np.asarray([len(g) for g in groups])
            samples = sums[draws].sum(1) / counts[draws].sum(1)
            metrics[name]["brier_minus_constant_95"] = np.quantile(samples, [0.025, 0.975]).tolist()
    metrics["censored_rounds"] = censored
    metrics["checkpoint_sha256"] = hashlib.sha256(CHECKPOINT.read_bytes()).hexdigest()
    metrics["data_sha256"] = {
        name: hashlib.sha256((DATA / name).read_bytes()).hexdigest()
        for name in ("actions.jsonl.gz", "games.jsonl.gz", "public-states.jsonl.gz")
    }
    (HERE / "fit.json").write_text(json.dumps(metrics, indent=2) + "\n")


if __name__ == "__main__":
    main()
