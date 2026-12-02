"""Compare a qualified teacher, raw planner, and both frozen students in fresh games."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import torch

from colonist_rl.evaluation import evaluate_blocks
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.race_to_ten import RaceToTenPolicy
from tools.race_distill_study import load_students, require_confirmation
from tools.race_teacher_study import SEEDS, _interval, _PublicActor, _source, _write

_BOARD_SEEDS = tuple(range(168521200, 168521216))
_LINEUP = ("heuristic",) * 3


class _StudentReadout:
    def __init__(self, actor):
        self.actor = actor
        self.raw = PublicTurnPlannerPolicy()
        self.changes = Counter()

    def eval(self):
        self.actor.eval()
        return self

    def modules(self):
        return self.actor.modules()

    def act(self, view, memory=None, *, deterministic=True):
        return self.actor.act(view, memory, deterministic=deterministic)

    def trace(self, step):
        raw = self.raw.act(step.before)
        if not any(step.action is action for action in step.before.legal_actions):
            raise ValueError("student selected an action outside its exact menu")
        if step.action != raw:
            self.changes[f"{raw.kind} -> {step.action.kind}"] += 1


def _bytes_sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(confirmation: Path, fit: Path, out: Path):
    source = _source()
    require_confirmation(
        json.loads(confirmation.read_bytes()), source=source, board_seeds=SEEDS["confirmation"]
    )
    summary = json.loads((fit / "summary.json").read_bytes())
    checkpoint = fit / "students.pt"
    if (
        summary.get("schema") != "colonist-rl.race-distillation/1"
        or summary.get("teacher_confirmation_sha256") != _bytes_sha(confirmation)
        or summary.get("students_sha256") != _bytes_sha(checkpoint)
    ):
        raise ValueError("student checkpoint is outside the qualified teacher's fit")
    receipt = {
        "schema": "colonist-rl.race-student-games/1",
        "source": source,
        "board_seeds": list(_BOARD_SEEDS),
        "students_sha256": _bytes_sha(checkpoint),
        "confirmation_sha256": _bytes_sha(confirmation),
    }
    out.mkdir(parents=True, exist_ok=False)
    _write(out / "intent.json", receipt)
    teacher = RaceToTenPolicy()
    policies = {
        "teacher": _PublicActor(teacher, ranks=True),
        "raw": _PublicActor(PublicTurnPlannerPolicy()),
    }
    policies.update(
        {name: _StudentReadout(actor) for name, actor in load_students(checkpoint, teacher).items()}
    )
    journals = {name: {} for name in policies}
    with (out / "games.jsonl").open("x") as games:
        for seed in _BOARD_SEEDS:
            for name, policy in policies.items():

                def journal(row, *, arm=name):
                    games.write(json.dumps({"arm": arm, **row}, allow_nan=False) + "\n")
                    games.flush()

                result = evaluate_blocks(
                    policy,
                    candidate="graph",
                    board_seeds=[seed],
                    opponent_lineup=_LINEUP,
                    no_offers=True,
                    corrected_topology=True,
                    on_game_end=journal,
                    on_candidate_step=policy.trace if isinstance(policy, _StudentReadout) else None,
                )
                if result["resolved_games"] != 4:
                    raise RuntimeError(f"unresolved student evaluation board {seed} for {name}")
                journals[name][seed] = result["outcomes"]
    if source != _source():
        raise RuntimeError("gameplay source changed before results were recorded")
    receipt["games"] = 4 * len(policies) * len(_BOARD_SEEDS)
    receipt["arms"] = {}
    for name, board_rows in journals.items():
        rows = [row for board in board_rows.values() for row in board]
        kinds = Counter()
        for row in rows:
            kinds.update(row["action_kind_counts"])
        receipt["arms"][name] = {
            "wins": sum(row["won"] for row in rows),
            "mean_vp": sum(row["victory_points"] for row in rows) / len(rows),
            "mean_game_p95_ms": sum(row["decision_latency_ms_p95"] for row in rows) / len(rows),
            "actions": dict(kinds),
        }
        if isinstance(policy := policies[name], _StudentReadout):
            receipt["arms"][name]["changes_from_raw_at_student_views"] = dict(policy.changes)
    receipt["ssl_contrasts"] = {}
    for other in ("without_ssl", "teacher", "raw"):
        deltas = [
            sum(row["won"] for row in journals["with_ssl"][seed])
            - sum(row["won"] for row in journals[other][seed])
            for seed in _BOARD_SEEDS
        ]
        receipt["ssl_contrasts"][other] = {
            "extra_wins": sum(deltas),
            "rate_difference": sum(deltas) / (4 * len(deltas)),
            "board_interval": _interval(deltas),
        }
    _write(out / "result.json", receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirmation", type=Path, required=True)
    parser.add_argument("--fit", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(1)
    print(json.dumps(run(args.confirmation, args.fit, args.out), indent=2))


if __name__ == "__main__":
    main()
