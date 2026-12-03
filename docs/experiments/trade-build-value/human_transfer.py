"""Transport the frozen championship forecast to independently sourced STAC trades."""

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from itertools import zip_longest
from pathlib import Path

import numpy as np
from colonist_rl.adapters.observation_io import view_from_dict
from forecast import CLASSES, PublicPrefixTracker, probabilities_from_prefix


HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2] / "datasets/stac-decisions-v1"
PROTOCOL = json.loads((HERE / "diagnostic-protocol.json").read_text())["human_transport"]
MODELS = ("prior", "terms", "history")
SPENDS = dict(zip(("BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"), CLASSES[:4]))


def load_games(partition):
    folder = DATA / partition
    manifest = json.loads((folder / "manifest.json").read_text())
    for name, expected in manifest["file_sha256"].items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == expected
    games = defaultdict(list)
    with gzip.open(folder / "decisions.jsonl.gz", "rt") as x, gzip.open(folder / "labels.jsonl.gz", "rt") as y:
        for raw, target in zip_longest(x, y):
            d, label = json.loads(raw), json.loads(target)
            assert d["id"] == label["id"]
            if d["kind"] == "ordinary":
                games[d["game_id"]].append((d, label))
    return games


def observed_spend(rows, index, actor, turn):
    """Demand an explicit close and a fully verified prefix up to the spend or close."""
    last = rows[index][0]["event_index"]
    spend = None
    for d, label in rows[index + 1:]:
        ctx = d["observation"]["observation"]["context"]
        if ctx["turn_number"] != turn:
            break
        if spend is None and d["event_index"] != last + 1:
            return None, "gap_before_spend_or_end"
        last = d["event_index"]
        kind = label["human_action_kind"]
        if spend is None and (kind is None or label["phase"] is None):
            return None, "unverified_action_before_spend_or_end"
        if kind in SPENDS and spend is None:
            assert ctx["actor"] == actor and label["human_action"]
            spend = (SPENDS[kind], last)
        if kind == "END_TURN":
            assert ctx["turn_owner"] == ctx["actor"] == actor and label["human_action"]
            return spend or ("no_build", last), None
    return None, "unclosed_turn"


def extract(partition):
    records, excluded = [], Counter()
    games = load_games(partition)
    total = 0
    for game, rows in sorted(games.items()):
        rows.sort(key=lambda pair: pair[0]["event_index"])
        trackers = defaultdict(PublicPrefixTracker)
        seen_turns = set()
        for i, (d, label) in enumerate(rows):
            view = view_from_dict(d["observation"])
            actor, turn = view.player_id, view.context.turn_number
            tracker = trackers[actor]
            tracker.observe(view)
            if label["next_completed_domestic"] is not True:
                continue
            total += 1
            offer = label["next_offer"]
            assert actor == view.context.turn_owner == offer["proposer"] and actor != offer["recipient"]
            assert all(n >= k for n, k in zip(view.hand, offer["give"], strict=True))
            price = [(offer["give"], offer["receive"])]
            public = tracker.prefix(view)
            scores = {model: probabilities_from_prefix(price, model, public)[0].tolist() for model in MODELS}
            target, reason = observed_spend(rows, i, actor, turn)
            if reason:
                excluded[reason] += 1
                continue
            cls, event = target
            records.append(dict(game=game, turn=turn, actor=actor, recipient=offer["recipient"],
                                source_event=d["event_index"], label_event=event, target=cls,
                                give=offer["give"], receive=offer["receive"], prefix=public,
                                first_included_deal_of_turn=turn not in seen_turns, p=scores))
            seen_turns.add(turn)
    assert total == len(records) + sum(excluded.values())
    return records, dict(games=len(games), completed=total, included=len(records), excluded=dict(excluded))


def metrics(records):
    label = np.asarray([CLASSES.index(row["target"]) for row in records])
    game_ids = sorted({r["game"] for r in records})
    groups = np.asarray([game_ids.index(row["game"]) for row in records])
    per_board = np.bincount(groups)
    truth = np.eye(len(CLASSES))[label]
    by_model, arrays = {}, {}
    for model in MODELS:
        p = np.asarray([row["p"][model] for row in records])
        assert np.isfinite(p).all() and (p > 0).all() and np.allclose(p.sum(axis=1), 1)
        top = p.argmax(axis=1)
        loss = -np.log(p[np.arange(len(p)), label])
        brier = ((p - truth) ** 2).sum(axis=1)
        correct = (top == label).astype(int)
        arrays[model] = (loss, brier, correct)
        confidence = p.max(axis=1)
        bins = []
        for lo in (0, .2, .4, .6, .8):
            mask = (confidence >= lo) & (confidence < lo + .2 + (1e-12 if lo == .8 else 0))
            if mask.any():
                bins.append(dict(lower=lo, n=int(mask.sum()), mean_confidence=float(confidence[mask].mean()),
                                 accuracy=float(correct[mask].mean())))
        confusion = np.zeros((len(CLASSES), len(CLASSES)), dtype=int)
        np.add.at(confusion, (label, top), 1)
        by_model[model] = dict(correct=int(correct.sum()), accuracy=float(correct.mean()),
                               nll=float(loss.mean()), brier=float(brier.mean()), confusion=confusion.tolist(),
                               top_probability_bins=bins,
                               by_board={name: dict(n=int(per_board[i]), correct=int(correct[groups==i].sum()),
                                                    nll=float(loss[groups==i].mean()))
                                         for i, name in enumerate(game_ids)})
    cfg = PROTOCOL["bootstrap"]
    draws = np.random.default_rng(cfg["seed"]).integers(len(game_ids), size=(cfg["resamples"], len(game_ids)))
    comparisons = {}
    for ref in ("prior", "terms"):
        diffs = {}
        for j, outcome in enumerate(("nll", "brier", "accuracy")):
            delta = arrays["history"][j] - arrays[ref][j]
            sums = np.bincount(groups, weights=delta)
            sampled = sums[draws].sum(axis=1) / per_board[draws].sum(axis=1)
            diffs[outcome] = dict(difference=float(delta.mean()),
                                  board_ci95=np.quantile(sampled, [.025,.975]).tolist())
        comparisons["history_minus_" + ref] = diffs
    return dict(n=len(records), boards=len(game_ids), exact_prefix=sum(r["prefix"] is not None for r in records),
                classes=CLASSES, models=by_model, paired=comparisons)


def main(partition, out):
    records, coverage = extract(partition)
    result = dict(coverage=coverage, all=metrics(records),
                  first_per_turn=metrics([r for r in records if r["first_included_deal_of_turn"]]))
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{partition}.json").write_text(json.dumps(result, indent=2) + "\n")
    raw = b"".join(json.dumps(r, sort_keys=True, separators=(",", ":")).encode() + b"\n" for r in records)
    (out / f"{partition}-predictions.jsonl.gz").write_bytes(gzip.compress(raw, mtime=0))
    print(partition, coverage, {k: (v["correct"], round(v["nll"], 4)) for k,v in result["all"]["models"].items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("partition", choices=["development", "holdout"])
    parser.add_argument("--out", type=Path, default=HERE / "human-transfer")
    args = parser.parse_args()
    main(args.partition, args.out)
