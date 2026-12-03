"""Five-class spend forecast on Season 35 completed domestic trades."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
PROTOCOL = json.loads((HERE / "protocol.json").read_bytes())
RESOURCES = PROTOCOL["resource_order"]
CLASSES = PROTOCOL["class_order"]
SEATS = (1, 2, 3, 4)
PIECES = {"road", "settlement", "city"}
EVENTS = {"roll", "end", "production_or_grant", "bank_shortage", "move_robber",
          "rob", "discard", "largest_army", "longest_road", "trade", "build",
          "buy_dev", "play_dev"}
TERMS = [f"{leg}_{r}" for leg in ("out", "in") for r in RESOURCES]
PREFIX = ["own_rolls/10", "post_setup_roads/5", "current_settlements/3",
          "cities/2", "dev_purchases/5", "turn_receipt_cards/4",
          "earlier_turn_builds_or_buys/2", "earlier_turn_exchanges/2"]
SCALES = np.asarray([10, 5, 3, 2, 5, 4, 2, 2])


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seat(value):
    return type(value) is int and value in SEATS


def domestic(event):
    return event[0] == "trade" and len(event) > 2 and event[2] != "bank"


def setup_end(events):
    cursor = 0
    for step, owner in enumerate((1, 2, 3, 4, 4, 3, 2, 1)):
        pieces = []
        while cursor < len(events):
            event = events[cursor]
            cursor += 1
            if event == ["end", owner]:
                break
            if event[:2] == ["build", owner]:
                pieces.append(event[2])
            elif step < 4 or event[:2] != ["production_or_grant", owner]:
                return None
        if pieces != ["settlement", "road"] or events[cursor - 1] != ["end", owner]:
            return None
    return cursor


def supported(events, owner):
    rolls = [e for e in events if e[0] == "roll"]
    if len(rolls) != 1 or rolls[0][1] != owner or events[-1] != ["end", owner]:
        return False
    for e in events:
        if e[0] not in EVENTS or (e[0] != "bank_shortage" and (len(e) < 2 or not seat(e[1]))):
            return False
        if e[0] in {"build", "buy_dev"} and e[1] != owner:
            return False
        if e[0] == "build" and (len(e) != 3 or e[2] not in PIECES):
            return False
        if e[0] == "production_or_grant" and any(r not in RESOURCES for r in e[2:]):
            return False
    return True


def priced_legs(event, owner):
    """Embedded fact rows define left leg from the first listed seat's perspective."""
    if len(event) != 5:
        return "unparsed_price", None
    _, left, right, paid, gained = event
    if not seat(left) or not seat(right) or left == right or owner not in (left, right):
        return "ambiguous_participants", None
    if any(not isinstance(b, list) or not b or any(r not in RESOURCES for r in b)
           for b in (paid, gained)) or Counter(paid) == Counter(gained):
        return "ambiguous_price", None
    return None, (paid, gained) if owner == left else (gained, paid)


@dataclass
class Example:
    game: str
    turn: int
    index: int
    end_index: int
    owner: int
    raw_trade: list
    outgoing: list
    incoming: list
    prefix: list
    target: str
    target_index: int

    def features(self):
        legs = [basket.count(r) for basket in (self.outgoing, self.incoming) for r in RESOURCES]
        return np.r_[legs, np.asarray(self.prefix) / SCALES]


def covered_turn(game, events, begin, end, turn, owner, history, counts):
    # Index the label independently from the prefix that produces the feature vector.
    next_spend = ("no_build", end)
    targets = {}
    for i in range(end - 1, begin - 1, -1):
        e = events[i]
        if domestic(e):
            targets[i] = next_spend
        if e[0] in {"build", "buy_dev"}:  # All spends verified to belong to owner.
            next_spend = (e[2] if e[0] == "build" else "buy_dev", i)
    h = history[owner]
    receipts = spends = exchanges = 0
    rolled = False
    examples = []
    for i in range(begin, end):
        e = events[i]
        if e[0] == "roll":
            rolled = True
            h["roll"] += 1
        elif e[0] == "production_or_grant" and e[1] == owner:
            receipts += len(e) - 2
        elif e[0] in {"build", "buy_dev"}:
            kind = e[2] if e[0] == "build" else "buy_dev"
            h[kind] += 1
            spends += 1
        elif e[0] == "trade":
            if domestic(e):
                why, legs = priced_legs(e, owner)
                if not rolled:
                    counts["pre_roll"] += 1
                elif why:
                    counts[why] += 1
                else:
                    prefix = [h["roll"], h["road"], 2 + h["settlement"] - h["city"],
                              h["city"], h["buy_dev"], receipts, spends, exchanges]
                    label, label_index = targets[i]
                    examples.append(Example(game, turn, i, end, owner, e, *legs,
                                            prefix, label, label_index))
                    counts["included"] += 1
            if owner in e[1:3]:
                exchanges += 1
    return examples


def extract(game):
    events = game["events"]
    total = sum(map(domestic, events))
    exclusions = ("setup_unverified", "setup_domestic", "unsupported_turn_or_subsequent_prefix",
                  "missing_explicit_turn_end", "ambiguous_participants", "ambiguous_price",
                  "unparsed_price", "pre_roll", "included")
    counts = Counter({why: 0 for why in exclusions})
    counts["domestic_total"] = total
    rows = []
    start = setup_end(events)
    if start is None:
        counts["setup_unverified"] = total
        return rows, counts
    counts["setup_domestic"] = sum(map(domestic, events[:start]))
    history = defaultdict(Counter)
    turn, owner = 1, 1
    for i in range(start, len(events)):
        if events[i][0] != "end":
            continue
        if not supported(events[start:i + 1], owner):
            counts["unsupported_turn_or_subsequent_prefix"] += sum(map(domestic, events[start:]))
            break
        rows.extend(covered_turn(game["id"], events, start, i, turn, owner, history, counts))
        start, turn, owner = i + 1, turn + 1, owner % 4 + 1
    else:
        counts["missing_explicit_turn_end"] = sum(map(domestic, events[start:]))
    assert sum(counts.values()) == 2 * total
    return rows, counts


def probabilities(x, weights):
    logits = x @ weights
    logits -= logits.max(axis=1, keepdims=True)
    exps = np.exp(logits)
    return exps / exps.sum(axis=1, keepdims=True)


def fit(x, y):
    """Symmetric five-class ridge regression using full Newton steps and backtracking."""
    features, classes = x.shape[1], len(CLASSES)
    weights = np.zeros((features, classes))
    precision = np.repeat(4., features)
    precision[0] = 1.
    ridge = np.diag(np.repeat(precision, classes))
    observed = np.eye(classes)[y]

    def loss(w):
        p = probabilities(x, w)
        return -np.log(p[np.arange(len(y)), y]).sum() + .5 * np.sum(precision[:, None] * w**2)

    for _ in range(100):
        p = probabilities(x, weights)
        gradient = x.T @ (p - observed) + precision[:, None] * weights
        if np.max(np.abs(gradient)) < 1e-7:
            break
        covariance = p[:, :, None] * (np.eye(classes)[None, :, :] - p[:, None, :])
        curvature = np.einsum("ni,nj,nab->iajb", x, x, covariance, optimize=True)
        delta = np.linalg.solve(curvature.reshape(ridge.shape) + ridge, gradient.ravel())
        step = 1.
        old_loss = loss(weights)
        while step >= 1e-8:
            updated = weights - step * delta.reshape(weights.shape)
            if loss(updated) <= old_loss + 1e-12:
                break
            step /= 2
        if step < 1e-8:
            raise RuntimeError("Newton step too small")
        weights = updated
    else:
        raise RuntimeError("multinomial model failed to converge")
    return weights.round(12)


def arrays(rows):
    x = np.vstack([row.features() for row in rows])
    y = np.array([CLASSES.index(row.target) for row in rows])
    return np.column_stack((np.ones(len(x)), x)), y


def metrics(p, y):
    top = p.argmax(axis=1)
    losses = -np.log(p[np.arange(len(y)), y])
    correct = top == y
    cm = np.zeros((len(CLASSES), len(CLASSES)), dtype=int)
    np.add.at(cm, (y, top), 1)
    per_class = {}
    for i, name in enumerate(CLASSES):
        support, predicted = int(cm[i].sum()), int(cm[:, i].sum())
        per_class[name] = {"true": support, "predicted": predicted,
                           "precision": float(cm[i, i] / predicted) if predicted else None,
                           "recall": float(cm[i, i] / support) if support else None}
    output = {"rows": len(y), "log_loss": float(losses.mean()), "accuracy": float(correct.mean()),
              "per_class": per_class, "confusion_actual_rows_predicted_columns": cm.tolist()}
    return output, (losses, correct.astype(float))


def compare(rows, probs, y, ids):
    reports, outcomes = {}, {}
    for name, p in probs.items():
        reports[name], outcomes[name] = metrics(p, y)
    board = np.array([ids.index(row.game) for row in rows])
    sizes = np.bincount(board, minlength=len(ids))
    # Resample board IDs and retain all included trades even for unequal board sizes.
    rng = np.random.default_rng(198955718)
    boot = rng.integers(len(ids), size=(20000, len(ids)))
    totals = sizes[boot].sum(axis=1)
    pairs = {}
    for a, b in (("terms_and_prefix", "class_prior"), ("terms_and_prefix", "terms"),
                 ("terms", "class_prior")):
        differences = [outcomes[b][0] - outcomes[a][0], outcomes[a][1] - outcomes[b][1]]
        entry = {}
        for label, diff in zip(("log_loss_improvement", "accuracy_gain"), differences, strict=True):
            grouped = np.bincount(board, weights=diff, minlength=len(ids))
            draws = grouped[boot].sum(axis=1) / totals
            entry[label] = {"estimate": float(diff.mean()),
                            "whole_board_percentile_95": np.quantile(draws, [.025, .975]).tolist()}
        pairs[f"{a}_over_{b}"] = entry
    return {"models": reports, "paired_differences": pairs}


def save(name, obj):
    (HERE / name).write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")


def main():
    split = json.loads((HERE / "split.json").read_bytes())
    path = REPO / PROTOCOL["source"]
    assert sha(path) == split["source_sha256"] and sha(HERE / "protocol.json") == split["protocol_sha256"]
    with gzip.open(path, "rt") as src:
        header = json.loads(next(src))
        games = {g["id"]: g for g in map(json.loads, src)}
    ids = sorted(games, key=lambda g: hashlib.sha256(("s35-spend-v1/" + g).encode()).hexdigest())
    assert set(ids) == {entry["id"] for entry in header["games"]}
    assert len(ids) == 105 and ids[:70] == split["development"] and ids[70:] == split["evaluation"]
    boards = [json.dumps(g["board"], sort_keys=True) for g in games.values()]
    assert len(set(boards)) == len(boards)

    samples, coverage = {}, {}
    for panel in ("development", "evaluation"):
        coll, counts, board_rows = [], Counter(), {}
        for game_id in split[panel]:
            rows, game_counts = extract(games[game_id])
            assert len(rows) == game_counts["included"]
            coll.extend(rows)
            counts.update(game_counts)
            board_rows[game_id] = len(rows)
        samples[panel] = coll
        coverage[panel] = {"boards_with_examples": sum(v > 0 for v in board_rows.values()),
                           "eligible_per_board": board_rows, "exchange_counts": dict(sorted(counts.items())),
                           "active_seat_listed_second": sum(r.owner == r.raw_trade[2] for r in coll),
                           "unique_exchange_turns": len({(r.game, r.turn) for r in coll}),
                           "class_counts": dict(Counter(r.target for r in coll))}
    assert sum(p["exchange_counts"]["domestic_total"] for p in coverage.values()) == 1366

    x, y = arrays(samples["development"])
    rows = samples["evaluation"]
    ex, ey = arrays(rows)
    prior = (np.bincount(y, minlength=len(CLASSES)) + 1) / (len(y) + len(CLASSES))
    probs = {"class_prior": np.tile(prior, (len(ey), 1))}
    parameters = {"source_sha256": sha(path), "split_sha256": sha(HERE / "split.json"),
                  "classes": CLASSES, "class_prior": prior.tolist(), "fitted_only_on": "development"}
    for name, features in (("terms", TERMS), ("terms_and_prefix", TERMS + PREFIX)):
        columns = len(features) + 1
        w = fit(x[:, :columns], y)
        parameters[name] = {"features": ["intercept", *features], "weights": w.tolist()}
        probs[name] = probabilities(ex[:, :columns], w)
    save("parameters.json", parameters)
    evaluation = compare(rows, probs, ey, split["evaluation"])
    first = {}
    for i, r in enumerate(rows):
        first.setdefault((r.game, r.turn), i)
    indices = list(first.values())
    sensitivity = compare([rows[i] for i in indices], {k: v[indices] for k, v in probs.items()},
                          ey[indices], split["evaluation"])
    i = min(range(len(rows)), key=lambda j: (rows[j].owner != rows[j].raw_trade[2],
                                             rows[j].game, rows[j].index))
    r = rows[i]
    example = {**vars(r), "raw_label_event": games[r.game]["events"][r.target_index],
               "prediction": {k: dict(zip(CLASSES, v[i].tolist(), strict=True)) for k, v in probs.items()}}
    summary = {"scope": PROTOCOL["purpose"], "coverage": coverage, "evaluation": evaluation,
               "first_trade_per_turn_sensitivity": sensitivity, "example": example,
               "inputs": {"archive_sha256": sha(path), "protocol_sha256": sha(HERE / "protocol.json"),
                          "split_sha256": sha(HERE / "split.json"), "runner_sha256": sha(Path(__file__)),
                          "parameters_sha256": sha(HERE / "parameters.json")}}
    save("summary.json", summary)
    for name, value in evaluation["models"].items():
        print(name, value["rows"], round(value["accuracy"], 3), round(value["log_loss"], 3))


if __name__ == "__main__":
    main()
