"""Fit the Practice opponent and score its tournament purchase model on separate boards."""

import gzip
import hashlib
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import torch

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import PublicPlayer
from colonist_rl.planner.human_spending import (
    KINDS,
    PURCHASES,
    menu_inputs,
    purchase_features,
    purchase_offset,
)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
ARCHIVE = ROOT / "docs/experiments/tournament-replays-2026-12-02/data/champs-s35-d1.jsonl.gz"
SPLIT = ROOT / "docs/experiments/trade-scorer-replay/tournament-spending/split.json"
STAC = ROOT / "datasets/stac-decisions-v1/development"
MODEL = ROOT / "src/colonist_rl/planner/human_spending.json"


def championship_examples(game):
    players = [PublicPlayer(i, 0, 0, 0) for i in range(4)]
    started, free_roads = False, 0
    for event in game["events"]:
        kind = event[0]
        if kind == "end":
            free_roads = 0
            continue
        if kind == "bank_shortage":
            continue
        who = event[1] - 1
        p = players[who]
        paid = None
        if kind == "roll":
            started = True
        elif kind == "build":
            piece = event[2]
            paid = "BUILD_" + piece.upper()
            if piece == "road":
                p = replace(p, roads_left=p.roads_left - 1)
                if free_roads:
                    free_roads -= 1
                    paid = None
            elif piece == "settlement":
                p = replace(
                    p, settlements_left=p.settlements_left - 1, victory_points=p.victory_points + 1
                )
            elif piece == "city":
                p = replace(
                    p,
                    settlements_left=p.settlements_left + 1,
                    cities_left=p.cities_left - 1,
                    victory_points=p.victory_points + 1,
                )
            else:
                raise ValueError(piece)
        elif kind == "buy_dev":
            paid = "BUY_DEVELOPMENT_CARD"
            p = replace(p, development_count=p.development_count + 1)
        elif kind == "play_dev":
            card = event[2]
            p = replace(
                p,
                development_count=p.development_count - 1,
                played_knights=p.played_knights + (card == "knight"),
            )
            if card == "road_building":
                free_roads = 2
        elif kind in ("largest_army", "longest_road"):
            flag = "has_" + kind
            for i, other in enumerate(players):
                if getattr(other, flag) and i != who:
                    players[i] = replace(
                        other, victory_points=other.victory_points - 2, **{flag: False}
                    )
            if not getattr(p, flag):
                p = replace(p, victory_points=p.victory_points + 2, **{flag: True})
        if started and paid:
            # The target action has not yet been applied to the public feature state.
            yield purchase_features(players[who], players), PURCHASES.index(paid)
        assert min(p.roads_left, p.settlements_left, p.cities_left, p.development_count) >= 0
        players[who] = p
    for seat, score in game["scoresBySeat"]:
        p = players[seat - 1]
        assert 0 <= score - p.victory_points <= min(5, p.development_count)


def stac_training():
    rows = []
    with (
        gzip.open(STAC / "decisions.jsonl.gz", "rt") as decisions,
        gzip.open(STAC / "labels.jsonl.gz", "rt") as labels,
    ):
        for raw_d, raw_l in zip(decisions, labels, strict=True):
            d, label = json.loads(raw_d), json.loads(raw_l)
            assert d["id"] == label["id"]
            if d["kind"] != "ordinary" or not label.get("human_action"):
                continue
            view = view_from_dict(d["observation"])
            c = view.context
            if (
                c.kind not in ("TURN", "PLAY_TURN")
                or not c.has_rolled
                or c.offer
                or c.actor != c.turn_owner
                or c.actor != view.player_id
                or c.free_roads
                or c.discard_remaining
            ):
                continue
            public, features, mask = menu_inputs(view)
            if not mask[0] or mask.sum() < 2:
                continue
            action = KINDS.index(label["human_action"]["kind"])
            assert mask[action]
            rows.append((public, features, mask, action))
    return map(np.asarray, zip(*rows, strict=True))


def fit(x, labels, nclasses, *, offset=None, masks=None):
    x = torch.as_tensor(x, dtype=torch.float64)
    y = torch.as_tensor(labels, dtype=torch.long)
    weights = torch.zeros((x.shape[1], nclasses), dtype=torch.float64, requires_grad=True)
    optimizer = torch.optim.LBFGS(
        [weights],
        max_iter=300,
        tolerance_grad=1e-8,
        tolerance_change=1e-12,
        line_search_fn="strong_wolfe",
    )

    def loss():
        optimizer.zero_grad()
        scores = x @ weights
        if offset is not None:
            scores = scores + torch.as_tensor(offset)
        if masks is not None:
            scores = scores.masked_fill(~torch.as_tensor(masks), float("-inf"))
        value = (
            torch.nn.functional.cross_entropy(scores, y, reduction="sum") + weights.square().sum()
        )
        value.backward()
        return value

    optimizer.step(loss)
    return weights.detach().numpy()


def score(xs, ys, weights, prior):
    scores = np.asarray(xs) @ weights
    scores -= scores.max(axis=1, keepdims=True)
    probs = np.exp(scores)
    probs /= probs.sum(axis=1, keepdims=True)
    return {
        "purchases": len(ys),
        "model_correct": int((probs.argmax(axis=1) == ys).sum()),
        "frequency_correct": int((ys == prior.argmax()).sum()),
        "model_log_loss": float(-np.log(probs[np.arange(len(ys)), ys]).mean()),
        "frequency_log_loss": float(-np.log(prior[ys]).mean()),
    }


def main():
    torch.set_num_threads(1)
    split = json.loads(SPLIT.read_bytes())
    train, test = set(split["development"]), set(split["evaluation"])
    assert not train & test and len(train) == 70 and len(test) == 35
    archive = {}
    with gzip.open(ARCHIVE, "rt") as source:
        next(source)
        for game in map(json.loads, source):
            assert game["id"] not in archive
            archive[game["id"]] = list(championship_examples(game))
    assert archive.keys() == train | test
    rows = [row for game in sorted(train) for row in archive[game]]
    x, y = map(np.asarray, zip(*rows, strict=True))
    champ = fit(x, y, len(PURCHASES))
    counts = np.bincount(y, minlength=len(PURCHASES))
    prior = (counts + 1) / (counts.sum() + len(counts))
    log_prior = np.log(prior)
    public, features, masks, labels = stac_training()
    offset = np.zeros((len(labels), len(KINDS)))
    offset[:, 1:5] = purchase_offset(public, champ, log_prior)
    private = fit(features, labels, len(KINDS), offset=offset, masks=masks)
    model = {
        "kinds": KINDS,
        "purchases": PURCHASES,
        "division1": champ.round(12).tolist(),
        "purchase_log_prior": log_prior.round(12).tolist(),
        "stac": private.round(12).tolist(),
    }
    MODEL.write_text(json.dumps(model, separators=(",", ":")) + "\n")

    test_rows = [r for g in sorted(test) for r in archive[g]]
    xx, yy = map(np.asarray, zip(*test_rows, strict=True))
    by_board = {}
    for game in sorted(test):
        gx, gy = map(np.asarray, zip(*archive[game], strict=True))
        by_board[game] = score(gx, gy, champ, prior)
    report = {
        "training_division1_boards": len(train),
        "training_paid_purchases": len(y),
        "training_purchases_by_type": {k: int(n) for k, n in zip(PURCHASES, counts, strict=True)},
        "training_stac_menu_count": len(labels),
        "training_stac_boards": 5,
        "holdout_division1_boards": len(test),
        "holdout_division1": score(xx, yy, champ, prior),
        "holdout_by_board": by_board,
        "archive_gzip_sha256": hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),
        "split_sha256": hashlib.sha256(SPLIT.read_bytes()).hexdigest(),
        "model_sha256": hashlib.sha256(MODEL.read_bytes()).hexdigest(),
    }
    (HERE / "spending-results.json").write_text(json.dumps(report, indent=2) + "\n")
    print({k: v for k, v in report.items() if k != "holdout_by_board"})


if __name__ == "__main__":
    main()
