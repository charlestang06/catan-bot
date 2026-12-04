"""Test public resource estimates against human Monopoly payouts and realized steals."""

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from contextlib import ExitStack
from itertools import chain, pairwise
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import RESOURCES
from colonist_rl.incoming_trade_risk import possible_trade_hands

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
DATA = ROOT / "datasets/stac-decisions-v1"
MODELS = ("hand_size", "bounded_hands", "belief_mean")


def ordinary(split):
    with ExitStack() as stack:
        decisions, labels = (
            stack.enter_context(gzip.open(DATA / split / (name + ".jsonl.gz"), "rt"))
            for name in ("decisions", "labels")
        )
        for row, label in zip(map(json.loads, decisions), map(json.loads, labels), strict=True):
            assert row["id"] == label["id"]
            if row["kind"] == "ordinary":
                yield row, label.get("human_action")


def forecast(view, action):
    kind = action["kind"]
    people = (
        [action["partner"]]
        if kind == "MOVE_ROBBER"
        else [p.player_id for p in view.players if p.player_id != view.player_id]
    )
    beliefs = {b.player_id: b for b in view.beliefs}
    totals = {p.player_id: p.resource_count for p in view.players}
    idx = RESOURCES.index(action["resource"]) if kind == "PLAY_MONOPOLY" else None
    guesses = {m: np.zeros(5) for m in MODELS}
    uncertain_hand = False
    ambiguous_outcome = False
    for seat in people:
        bounds = beliefs[seat]
        candidates = np.array(possible_trade_hands(view, seat), dtype=float)
        assert len(candidates) and np.all(candidates.sum(axis=1) == totals[seat])
        mean = np.array(bounds.expected)
        assert np.isclose(mean.sum(), totals[seat]) and np.all(mean >= -1e-8)
        guesses["hand_size"] += totals[seat] / 5
        guesses["bounded_hands"] += candidates.mean(axis=0)
        guesses["belief_mean"] += mean
        uncertain_hand |= bounds.lower != bounds.upper
        if idx is None:
            ambiguous_outcome |= sum(x > 0 for x in bounds.upper) > 1
        else:
            ambiguous_outcome |= bounds.lower[idx] != bounds.upper[idx]
    if idx is None:
        guesses = {k: (a / totals[people[0]]).tolist() for k, a in guesses.items()}
    else:
        guesses = {k: float(a[idx]) for k, a in guesses.items()}
    return guesses, uncertain_hand, ambiguous_outcome


def resolve(row, action, after):
    current = row["observation"]["observation"]
    nxt = after["observation"]["observation"]
    actor = current["player_id"]
    if row["game_id"] != after["game_id"]:
        return None, "source_game_ends"
    if nxt["context"]["version"] != current["context"]["version"] + 1:
        return None, "missing_immediate_successor"
    if nxt["player_id"] != actor:
        return None, "successor_has_a_different_observer"
    delta = np.subtract(nxt["hand"], current["hand"])
    if action["kind"] == "PLAY_MONOPOLY":
        i = RESOURCES.index(action["resource"])
        assert delta[i] >= 0 and np.count_nonzero(np.delete(delta, i)) == 0
        flows = [
            e
            for e in nxt["events"]
            if e["sequence"] == nxt["context"]["version"] and e["kind"] == "PLAY_MONOPOLY"
        ]
        assert flows and sum(e["receive"][i] for e in flows if e["recipient"] == actor) == delta[i]
        return int(delta[i]), None
    events = [
        e
        for e in nxt["events"]
        if e["sequence"] == nxt["context"]["version"]
        and e["kind"] == "STEAL"
        and e["actor"] == actor
        and e["recipient"] == action["partner"]
    ]
    if not events or events[0]["resource"] is None:
        return None, "steal_type_unresolved"
    assert len(events) == 1 and events[0]["count"] == 1
    idx = RESOURCES.index(events[0]["resource"])
    assert np.array_equal(delta, np.eye(5, dtype=int)[idx])
    return idx, None


def decisions(split):
    rows, exclusions = [], Counter()
    stream = ordinary(split)
    # A sentinel ensures the last ordinary move of the source is counted too.
    for (row, action), following in pairwise(chain(stream, (None,))):
        if not action or action["kind"] not in ("PLAY_MONOPOLY", "MOVE_ROBBER"):
            continue
        if action["kind"] == "MOVE_ROBBER" and action["partner"] is None:
            exclusions["no_victim"] += 1
            continue
        raw = row["observation"]["observation"]
        assert action in raw["legal_actions"]
        view = view_from_dict(row["observation"])
        if action["kind"] == "MOVE_ROBBER" and not next(
            p.resource_count for p in view.players if p.player_id == action["partner"]
        ):
            exclusions["empty_victim"] += 1
            continue
        predictions, uncertain, ambiguous = forecast(view, action)
        if following is None:
            exclusions["end_of_corpus"] += 1
            continue
        observed, reason = resolve(row, action, following[0])
        if reason:
            exclusions[reason] += 1
            continue
        kind = action["kind"]
        if kind == "MOVE_ROBBER":
            target = np.eye(5)[observed]
            losses = {m: float(np.square(predictions[m] - target).sum()) for m in MODELS}
            outcome = RESOURCES[observed]
        else:
            losses = {m: abs(predictions[m] - observed) for m in MODELS}
            outcome = observed
        rows.append(
            {
                "game": row["game_id"],
                "id": row["id"],
                "strict": row["strict_public_prefix"],
                "kind": kind,
                "victim": action["partner"],
                "declaration": action["resource"],
                "uncertain_hand": uncertain,
                "ambiguous_outcome": ambiguous,
                "prediction": predictions,
                "observed": outcome,
                "loss": losses,
            }
        )
    return rows, dict(exclusions)


def scores(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["game"]].append([row["loss"][m] for m in MODELS])
    if not groups:
        return {"decisions": 0, "games": 0}
    means = np.array([np.mean(x, axis=0) for x in groups.values()])
    difference = means[:, 2] - means[:, 1]
    rng = np.random.default_rng(811339)
    interval = np.quantile(
        rng.choice(difference, (16000, len(difference))).mean(axis=1), [0.025, 0.975]
    )
    return {
        "decisions": len(rows),
        "games": len(groups),
        "equal_game_error": dict(zip(MODELS, means.mean(axis=0), strict=True)),
        "belief_minus_bounds": float(difference.mean()),
        "ci95_by_game": interval.tolist(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check"))
    args = parser.parse_args()
    result = {}
    records = []
    sources = [
        HERE / "check_hands.py",
        HERE / "PROTOCOL.md",
        ROOT / "src/colonist_rl/incoming_trade_risk.py",
        ROOT / "src/colonist_rl/beliefs.py",
    ]
    for split in ("development", "holdout"):
        rows, exclusions = decisions(split)
        records.extend(dict(split=split, **r) for r in rows)
        result[split] = {"exclusions": exclusions}
        sources.extend(DATA / split / file for file in ("decisions.jsonl.gz", "labels.jsonl.gz"))
        for kind in ("PLAY_MONOPOLY", "MOVE_ROBBER"):
            choices = [r for r in rows if r["kind"] == kind]
            result[split][kind] = {
                "all": scores(choices),
                **{
                    key: scores([r for r in choices if r[key]])
                    for key in ("uncertain_hand", "ambiguous_outcome", "strict")
                },
            }
    result["inputs"] = {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources
    }
    raw = b"".join((json.dumps(r, sort_keys=True) + "\n").encode() for r in records)
    result["journal_sha256"] = hashlib.sha256(raw).hexdigest()
    journal, summary = HERE / "decisions.jsonl.gz", HERE / "summary.json"
    if args.mode == "run":
        journal.write_bytes(gzip.compress(raw, mtime=0))
        summary.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert gzip.decompress(journal.read_bytes()) == raw
        assert json.loads(summary.read_bytes()) == result
    print(json.dumps(result["holdout"]))


if __name__ == "__main__":
    main()
