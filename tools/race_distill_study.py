"""Fit both students from the same qualified teacher and SSL TRAIN histories."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import torch

from colonist_rl.policy import policy_architecture, policy_from_architecture
from colonist_rl.race_distill import (
    DistilledRacePolicy,
    fit_matched_students,
    rank_episode,
)

_SCHEMA = "colonist-rl.race-distillation/1"
_EXPECTED_PARENT_SHA = "b3aae32ac36dc55f8ae26ec4676cc289243a6c540b959e1f8aa9786e5ddd0258"


def _sha(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def require_confirmation(summary: dict, *, source: dict, board_seeds: tuple[int, ...]) -> None:
    """Admit a complete, independently qualified teacher from the same frozen source."""
    counts = summary.get("wins", {})
    contrasts = summary.get("contrasts", {})
    games_per_arm = len(board_seeds) * 4
    if (
        summary.get("schema") != "colonist-rl.race-teacher-study/1"
        or summary.get("role") != "confirmation"
        or summary.get("advanced") is not True
        or len(board_seeds) != 64
        or summary.get("boards") != list(board_seeds)
        or summary.get("games") != games_per_arm * 3
        or summary.get("source") != source
        or set(counts) != {"teacher", "raw", "heuristic"}
        or any(type(n) is not int or not 0 <= n <= games_per_arm for n in counts.values())
    ):
        raise ValueError("distillation requires a qualified teacher with frozen source")
    for control in ("raw", "heuristic"):
        contrast = contrasts.get(control, {})
        interval = contrast.get("board_interval")
        difference = (counts["teacher"] - counts[control]) / games_per_arm
        if (
            difference < 0.08
            or contrast.get("rate_difference") != difference
            or not isinstance(interval, list)
            or len(interval) != 2
            or any(type(x) not in (int, float) or not math.isfinite(x) for x in interval)
            or not 0 < interval[0] <= interval[1] <= 1
        ):
            raise ValueError("distillation requires a qualified teacher against both controls")


def load_students(path: Path, proposer) -> dict[str, DistilledRacePolicy]:
    """Load the two frozen models as fast legal proposal scorers for evaluation."""
    from colonist_rl.race_ssl import public_forecast_view

    state = torch.load(path, map_location="cpu", weights_only=True)
    if state.get("schema") != _SCHEMA or set(state["models"]) != {"with_ssl", "without_ssl"}:
        raise ValueError("unsupported matched student checkpoint")
    actors = {}
    with torch.random.fork_rng(devices=[]):
        for name, weights in state["models"].items():
            model = policy_from_architecture(state["architecture"])
            model.load_state_dict(weights, strict=True)
            actors[name] = DistilledRacePolicy(
                model, proposer, project_view=public_forecast_view
            ).eval()
    return actors


def run(confirmation: Path, forecast: Path, parent_path: Path, out: Path) -> dict:
    from colonist_rl.race_ssl_capture import read_episode
    from colonist_rl.race_ssl_model import load_pretrained_backbone
    from colonist_rl.race_to_ten import RaceToTenPolicy
    from tools.race_teacher_study import SEEDS, _source

    from colonist_rl.training import load_checkpoint

    confirm_bytes = confirmation.read_bytes()
    require_confirmation(
        json.loads(confirm_bytes), source=_source(), board_seeds=SEEDS["confirmation"]
    )
    capture_path = forecast / "capture-summary.json"
    capture = json.loads(capture_path.read_bytes())
    ssl = json.loads((forecast / "ssl-summary.json").read_bytes())
    backbone_path = forecast / "ssl-backbone.pt"
    parent_sha, backbone_sha, capture_sha = (
        _sha(parent_path),
        _sha(backbone_path),
        _sha(capture_path),
    )
    if (
        parent_sha != _EXPECTED_PARENT_SHA
        or capture.get("parent_sha256") != parent_sha
        or ssl.get("parent_sha256") != parent_sha
        or ssl.get("capture_summary_sha256") != capture_sha
        or ssl.get("backbone_sha256") != backbone_sha
    ):
        raise ValueError("forecast, parent and SSL backbone must belong to the same frozen study")
    expected = {
        f"train/{seed}-{seat}-{arm}.json.gz": (seed, seat, arm)
        for seed in range(168520000, 168520032)
        for seat in range(4)
        for arm in ("raw", "student")
    }
    digests = {name: sha for name, sha in capture["episodes"].items() if name.startswith("train/")}
    if digests.keys() != expected.keys():
        raise ValueError("distillation requires both source arms on the complete SSL TRAIN split")
    for name, sha in digests.items():
        if _sha(forecast / name) != sha:
            raise ValueError(f"captured SSL TRAIN episode changed: {name}")

    out.mkdir(parents=True, exist_ok=False)
    teacher = RaceToTenPolicy()
    episodes = []
    labels_by_source = Counter()
    labels_by_action = Counter()
    pair_count = ties = 0
    with (out / "teacher-labels.jsonl").open("x") as journal:
        for name, (seed, seat, arm) in expected.items():
            episode = read_episode(forecast / name)
            if (episode.board_seed, episode.seat, episode.arm) != (seed, seat, arm):
                raise ValueError(f"captured SSL TRAIN episode identity changed: {name}")
            rows = rank_episode(
                tuple((row.view, row.action_index) for row in episode.rows), teacher
            )
            labelled = [i for i, row in enumerate(rows) if row.preferences]
            if labelled:
                episodes.append(rows[: labelled[-1] + 1])
            labels_by_source[arm] += len(labelled)
            for index in labelled:
                row = rows[index]
                candidates = {i for pair in row.preferences for i in (pair.left, pair.right)}
                labels_by_action.update({row.view.legal_actions[i].kind for i in candidates})
                pair_count += len(row.preferences)
                ties += sum(pair.target == 0.5 for pair in row.preferences)
                journal.write(
                    json.dumps(
                        {
                            "episode": name,
                            "version": row.view.context.version,
                            "own_ordinal": index,
                            "pairs": [asdict(pair) for pair in row.preferences],
                        },
                        sort_keys=True,
                        allow_nan=False,
                    )
                    + "\n"
                )
    parent, _ = load_checkpoint(parent_path)
    match = fit_matched_students(
        parent,
        tuple(episodes),
        initialize_ssl=lambda actor: load_pretrained_backbone(actor, backbone_path),
    )
    checkpoint_path = out / "students.pt"
    with checkpoint_path.open("xb") as file:
        torch.save(
            {
                "schema": _SCHEMA,
                "architecture": policy_architecture(parent),
                "models": {
                    "without_ssl": match.without_ssl.state_dict(),
                    "with_ssl": match.with_ssl.state_dict(),
                },
            },
            file,
        )
    summary = {
        "schema": _SCHEMA,
        "teacher_confirmation_sha256": hashlib.sha256(confirm_bytes).hexdigest(),
        "capture_summary_sha256": capture_sha,
        "parent_sha256": parent_sha,
        "backbone_sha256": backbone_sha,
        "label_journal_sha256": _sha(out / "teacher-labels.jsonl"),
        "students_sha256": _sha(checkpoint_path),
        "labelled_decisions": match.labelled_decisions,
        "labels_by_source": dict(labels_by_source),
        "candidate_labels_by_kind": dict(labels_by_action),
        "pairs": pair_count,
        "tied_pairs": ties,
        "updates_per_arm": match.updates,
        "losses": match.losses,
    }
    (out / "summary.json").write_text(json.dumps(summary, sort_keys=True, allow_nan=False) + "\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirmation", type=Path, required=True)
    parser.add_argument("--forecast", type=Path, required=True)
    parser.add_argument("--parent", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(1)
    print(json.dumps(run(args.confirmation, args.forecast, args.parent, args.out), sort_keys=True))


if __name__ == "__main__":
    main()
