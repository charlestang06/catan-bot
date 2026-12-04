"""Measure the playable tournament opponent on independent four-human STAC boards.

From the repository root:
PYTHONPATH=src .venv/bin/python docs/experiments/jsettlers-human-match/human_opponents/stac_opponent.py
"""

import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import Action
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.human_opponent import HumanTournamentPolicy
from colonist_rl.planner.human_spending import spending_kind

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[3] / "datasets/stac-decisions-v1"
PAID = {"BUY_DEVELOPMENT_CARD", "BUILD_ROAD", "BUILD_CITY", "BUILD_SETTLEMENT"}


def score(decisions, labels):
    by_board = defaultdict(lambda: defaultdict(Counter))
    scoring_kinds = defaultdict(Counter)
    for left, right in zip(decisions, labels, strict=True):
        row = json.loads(left)
        reference = json.loads(right)
        assert row["id"] == reference["id"] and row["game_id"] == reference["game_id"]
        if row["kind"] != "ordinary" or reference["human_action"] is None:
            continue
        view = view_from_dict(row["observation"])
        menu = {act.kind for act in view.legal_actions}
        groups = []
        if reference["phase"] == "setup":
            groups = [view.context.kind.lower()]
        elif reference["phase"] == "normal" and "END_TURN" in menu and len(menu) >= 2:
            groups = ["discretionary_postroll"]
        if not groups:
            continue
        # Both modes start from the same observable historical decision. An unchosen plan
        # on a prior snapshot must not become state for a later human decision.
        baseline = PlannerPolicy(hidden_vp_timing=True).act(view)
        candidate = HumanTournamentPolicy().act(view)
        observed = Action(**reference["human_action"])
        assert all(action in view.legal_actions for action in (observed, baseline, candidate))
        raw_kind = None
        if "discretionary_postroll" in groups:
            raw_kind = spending_kind(view)
            if raw_kind is not None:
                groups.append("spending_model_supported")
                if raw_kind != baseline.kind:
                    groups.append("raw_model_disagrees_with_v8")
                if candidate.kind != raw_kind:
                    groups.append("deployed_choice_differs_from_raw_score")
            if observed.kind in PAID:
                groups.append("human_paid_actions")
            if baseline != candidate:
                groups.append("changed_discretionary_postroll")
        counts = Counter(
            observations=1,
            previous_exact=int(baseline == observed),
            tournament_exact=int(candidate == observed),
            previous_kind=int(baseline.kind == observed.kind),
            tournament_kind=int(candidate.kind == observed.kind),
            raw_spending_kind_correct=int(raw_kind == observed.kind),
            raw_spending_supported=int(raw_kind is not None),
            action_changed=int(baseline != candidate),
            kind_changed=int(baseline.kind != candidate.kind),
            switched_to_human_kind=int(baseline.kind != observed.kind == candidate.kind),
            switched_away_from_human_kind=int(baseline.kind == observed.kind != candidate.kind),
        )
        for group in groups:
            by_board[row["game_id"]][group].update(counts)
        if "discretionary_postroll" in groups:
            scoring_kinds[observed.kind].update(counts)

    totals = defaultdict(Counter)
    for groups in by_board.values():
        for name, counts in groups.items():
            totals[name].update(counts)
    differences = {}
    for group, score_kind in (
        ("discretionary_postroll", "kind"),
        ("human_paid_actions", "kind"),
        ("build_initial_settlement", "exact"),
        ("build_initial_road", "exact"),
    ):
        data = [g[group] for g in by_board.values()]
        previous = np.array([r["previous_" + score_kind] for r in data])
        candidate = np.array([r["tournament_" + score_kind] for r in data])
        count = np.array([r["observations"] for r in data])
        assert np.all(count > 0)
        difference = candidate - previous
        draw = np.random.default_rng(91235).integers(0, len(data), (20000, len(data)))
        delta = difference[draw].sum(axis=1) / count[draw].sum(axis=1)
        differences[group] = {
            "direct_change": float(difference.sum() / count.sum()),
            "paired_board_bootstrap_95": np.quantile(delta, [0.025, 0.975]).tolist(),
            "improved_boards": int((difference > 0).sum()),
            "tied_boards": int((difference == 0).sum()),
        }
    return {
        "aggregate": totals,
        "paired_differences": differences,
        "by_board": by_board,
        "by_observed_spend_kind": scoring_kinds,
    }


def main():
    split = json.loads((DATA / "split.json").read_text())["holdout"]
    data = DATA / "holdout"
    manifest = json.loads((data / "manifest.json").read_text())
    for filename, digest in manifest["file_sha256"].items():
        assert hashlib.sha256((data / filename).read_bytes()).hexdigest() == digest
    with (
        gzip.open(data / "decisions.jsonl.gz", "rt") as decisions,
        gzip.open(data / "labels.jsonl.gz", "rt") as labels,
    ):
        results = score(decisions, labels)
    assert sorted(results["by_board"]) == sorted(split)
    assert results["aggregate"]["discretionary_postroll"]["observations"] == 585
    assert results["aggregate"]["human_paid_actions"]["observations"] == 300
    report = {
        "sample": (
            "Seven reserved STAC human league boards. One exact native snapshot per recorded "
            "action. Economic decisions require at least two legal action kinds including END_TURN. "
            "Opening matches mean the same legal target. Full action matches include terms/targets."
        ),
        "comparison": (
            "Each mode chooses on the same actor-relative pre-action observation, including the "
            "actor's available history, currently legal menu and own hand. Fresh policy instances "
            "prevent unrealized choices on earlier human snapshots from becoming policy memory. "
            "These are fixed-position imitation scores, not game outcomes."
        ),
        "source_checksums": manifest["file_sha256"],
        **results,
    }
    (HERE / "stac-opponent.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
