"""Public-only choice freeze and board-unit label-validation score rules."""

from __future__ import annotations

import math
import re
import time
from dataclasses import asdict
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.second_settlement_outcome import (
    FEATURE_COLUMNS,
    FrozenSecondSettlementValue,
    SecondSettlementOutcomePolicy,
    candidate_indices,
    public_features,
)
from tools.retired_opening_surrogate_rank import (
    ARCHIVED_COMMIT,
    ARCHIVED_FILE_SHA256,
    rank_receipt_same_menu,
)
from tools.second_settlement_counterfactual import read_verified_json, write_exclusive_json
from tools.second_settlement_readout import OpeningCaseData, _digest, board_bootstrap_95

_VALIDATION_BOARDS = set(range(157650048, 157650064))
_H_SCORE = FEATURE_COLUMNS.index("candidate_h_score")


def public_choices_from_receipt(receipt: dict, *, model: FrozenSecondSettlementValue) -> dict:
    """Choose from a saved public root before reading any rollout outcome."""
    if type(receipt) is not dict or receipt.get("format") != "second-settlement-case/1":
        raise ValueError("a detached public second-settlement receipt is required")
    body = receipt.get("public_observation")
    if _digest(body) != receipt.get("public_observation_sha256"):
        raise ValueError("public opening observation digest differs from receipt")
    view = view_from_dict({"format": "colonist-rl.observation", "version": 1, "observation": body})
    indices = tuple(receipt.get("candidate_indices", ()))
    raw_index = receipt.get("raw_index")
    if (
        not indices
        or indices[0] != raw_index
        or candidate_indices(view, raw_index) != indices
        or _digest([asdict(action) for action in view.legal_actions])
        != receipt.get("ordered_menu_sha256")
    ):
        raise ValueError("public opening candidate/menu binding differs from receipt")
    features = [list(public_features(view, view.legal_actions[index])) for index in indices]
    if _digest(features) != receipt.get("candidate_features_sha256"):
        raise ValueError("public opening features differ from frozen receipt")
    raw = PublicTurnPlannerPolicy()
    raw_plan = raw.plan(view)
    if (
        raw_plan.root_index != raw_index
        or raw_plan.first_action is not view.legal_actions[raw_index]
    ):
        raise ValueError("public raw planner differs from the saved opening root")
    started = time.perf_counter()
    learned = SecondSettlementOutcomePolicy(model, parent=raw).plan(view)
    latency = time.perf_counter() - started
    if (
        learned.root_index not in indices
        or learned.first_action is not view.legal_actions[learned.root_index]
    ):
        raise ValueError("public opening actor selected outside the original candidate menu")
    h_position = max(
        range(len(indices)),
        key=lambda position: (
            features[position][_H_SCORE],
            -view.legal_actions[indices[position]].target,
        ),
    )
    retired = rank_receipt_same_menu(receipt)
    if retired not in indices or not math.isfinite(latency):
        raise ValueError("public opening control or selection latency is invalid")
    return {
        "board_seed": receipt["board_seed"],
        "focal_seat": receipt["focal_seat"],
        "public_observation_sha256": receipt["public_observation_sha256"],
        "candidate_indices": list(indices),
        "raw_index": raw_index,
        "learned_index": learned.root_index,
        "h_production_index": indices[h_position],
        "retired_surrogate_index": retired,
        "learned_selection_seconds": latency,
    }


def freeze_public_choices(
    packet: Path,
    *,
    manifest_sha256: str,
    model: FrozenSecondSettlementValue,
    model_sha256: str,
    schedule: tuple[tuple[int, int], ...],
    output: Path,
    source_commit: str | None = None,
    source_tree: str | None = None,
) -> str:
    """Seal actor/control choices while the role still has no outcome run."""
    packet = Path(packet)
    if (packet / "run").exists():
        raise ValueError("public choices must be frozen before any outcome run")
    if (
        not isinstance(model, FrozenSecondSettlementValue)
        or re.fullmatch(r"[0-9a-f]{64}", model_sha256) is None
    ):
        raise ValueError("a byte-pinned public value model is required")
    manifest = read_verified_json(packet / "MANIFEST.json", manifest_sha256)
    if (
        manifest.get("format") != "second-settlement-role/1"
        or manifest.get("role") != "LABEL_VALIDATION"
        or manifest.get("world_count") != 8
        or manifest.get("schedule") != [list(identity) for identity in schedule]
        or len(manifest.get("cases", ())) != len(schedule)
    ):
        raise ValueError("label-validation public packet differs from the frozen schedule")
    choices = []
    for (board, seat), ref in zip(schedule, manifest["cases"], strict=True):
        if (
            ref.get("board_seed") != board
            or ref.get("focal_seat") != seat
            or ref.get("path") != f"cases/{board}-{seat}.json"
        ):
            raise ValueError("public choice case reference differs from schedule")
        receipt = read_verified_json(packet / ref["path"], ref["sha256"])
        choice = public_choices_from_receipt(receipt, model=model)
        if (choice["board_seed"], choice["focal_seat"]) != (board, seat):
            raise ValueError("public choice identity differs from saved case")
        choice["case_sha256"] = ref["sha256"]
        choices.append(choice)
    if (packet / "run").exists():
        raise ValueError("public choices must be frozen before any outcome run")
    return write_exclusive_json(
        output,
        {
            "format": "second-settlement-validation-choices/1",
            "role": "LABEL_VALIDATION",
            "manifest_sha256": manifest_sha256,
            "model_sha256": model_sha256,
            "choice_source_commit": source_commit,
            "choice_source_tree": source_tree,
            "retired_source_commit": ARCHIVED_COMMIT,
            "retired_source_sha256": ARCHIVED_FILE_SHA256,
            "choices": choices,
        },
    )


def score_frozen_validation(cases: tuple[OpeningCaseData, ...], choices: tuple[dict, ...]) -> dict:
    """Evaluate a sealed public choice map on fresh complete paired labels."""
    if (
        len(cases) != 64
        or {case.board_seed for case in cases} != _VALIDATION_BOARDS
        or any(
            {case.focal_seat for case in cases if case.board_seed == board} != set(range(4))
            for board in _VALIDATION_BOARDS
        )
        or any(len(case.indices) != 5 or len(case.wins[0]) != 8 for case in cases)
        or len(choices) != len(cases)
    ):
        raise ValueError("label validation requires exactly 16 fresh boards x 4 x 5 x 8")
    choice_map = {(row["board_seed"], row["focal_seat"]): row for row in choices}
    if len(choice_map) != len(cases):
        raise ValueError("label-validation choices are duplicate or incomplete")
    per_case = []
    arms = ("learned", "h_production", "retired_surrogate")
    for case in cases:
        choice = choice_map.get((case.board_seed, case.focal_seat))
        if choice is None or choice.get("raw_index") != case.indices[0]:
            raise ValueError("sealed choice differs from the saved raw root")
        positions = {}
        for arm in arms:
            key = f"{arm}_index"
            if choice.get(key) not in case.indices:
                raise ValueError("sealed choice is outside the saved candidate menu")
            positions[arm] = case.indices.index(choice[key])
        if choice.get("candidate_indices") is not None and choice["candidate_indices"] != list(
            case.indices
        ):
            raise ValueError("sealed candidate menu differs from outcome packet")
        win_freq = [sum(row) / len(row) for row in case.wins]
        margin_mean = [sum(row) / len(row) for row in case.margins]
        best = max(
            range(len(case.indices)),
            key=lambda position: (
                win_freq[position],
                margin_mean[position],
                -case.targets[position],
            ),
        )
        learned = positions["learned"]
        per_case.append(
            {
                "board_seed": case.board_seed,
                "focal_seat": case.focal_seat,
                "changed": learned != 0,
                "net_wins": sum(
                    int(candidate) - int(raw)
                    for candidate, raw in zip(case.wins[learned], case.wins[0], strict=True)
                ),
                "mean_margin_delta": margin_mean[learned] - margin_mean[0],
                "win_regret": {
                    arm: win_freq[best] - win_freq[position] for arm, position in positions.items()
                },
                "margin_regret": {
                    arm: margin_mean[best] - margin_mean[position]
                    for arm, position in positions.items()
                },
            }
        )
    boards = []
    for board in sorted(_VALIDATION_BOARDS):
        rows = [row for row in per_case if row["board_seed"] == board]
        boards.append(
            {
                "board_seed": board,
                "changed_roots": sum(row["changed"] for row in rows),
                "net_wins": sum(row["net_wins"] for row in rows),
                "mean_win_delta": sum(row["net_wins"] for row in rows) / 32,
                "mean_margin_delta": sum(row["mean_margin_delta"] for row in rows) / 4,
                "mean_win_regret": {
                    arm: sum(row["win_regret"][arm] for row in rows) / 4 for arm in arms
                },
                "mean_margin_regret": {
                    arm: sum(row["margin_regret"][arm] for row in rows) / 4 for arm in arms
                },
            }
        )
    win_regret = {
        arm: sum(row["mean_win_regret"][arm] for row in boards) / len(boards) for arm in arms
    }
    margin_regret = {
        arm: sum(row["mean_margin_regret"][arm] for row in boards) / len(boards) for arm in arms
    }

    def beats(control: str) -> bool:
        return (win_regret["learned"], margin_regret["learned"]) < (
            win_regret[control],
            margin_regret[control],
        )

    changed_roots = sum(row["changed_roots"] for row in boards)
    changed_boards = sum(row["changed_roots"] > 0 for row in boards)
    net_wins = sum(row["net_wins"] for row in boards)
    margin_delta = sum(row["mean_margin_delta"] for row in boards) / len(boards)
    gate = (
        "OPEN_H_PILOT"
        if changed_roots >= 8
        and changed_boards >= 4
        and net_wins >= 8
        and margin_delta >= 0
        and beats("h_production")
        and beats("retired_surrogate")
        else "STOP_LABEL_VALIDATION"
    )
    return {
        "format": "second-settlement-label-validation/1",
        "independent_unit": "logical_board",
        "board_count": len(boards),
        "case_count": len(cases),
        "matched_games": 2560,
        "changed_roots": changed_roots,
        "changed_boards": changed_boards,
        "learned_minus_raw_net_wins": net_wins,
        "learned_minus_raw_board_mean_win_delta": net_wins / 512,
        "learned_minus_raw_board_bootstrap_95": board_bootstrap_95(
            tuple(row["mean_win_delta"] for row in boards)
        ),
        "learned_minus_raw_mean_margin_delta": margin_delta,
        "board_mean_win_regret": win_regret,
        "board_mean_margin_regret": margin_regret,
        "boards": boards,
        "gate": gate,
    }
