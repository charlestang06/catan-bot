"""Board-unit paired win readout for frozen second-settlement counterfactuals."""

from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS
from tools.second_settlement_counterfactual import read_verified_json


def _digest(value) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_verified_packet(
    packet: Path, *, manifest_sha256: str, result_sha256: str
) -> tuple[OpeningCaseData, ...]:
    """Load only a complete, byte-verified role with every expected matched game."""
    packet = Path(packet)
    manifest = read_verified_json(packet / "MANIFEST.json", manifest_sha256)
    result = read_verified_json(packet / "run" / "RESULT.json", result_sha256)
    if (
        manifest.get("format") != "second-settlement-role/1"
        or result.get("format") != "second-settlement-run-result/1"
        or result.get("manifest_sha256") != manifest_sha256
        or result.get("role") != manifest.get("role")
        or result.get("planned_games") != manifest.get("planned_games")
        or result.get("completed_games") != manifest.get("planned_games")
        or (packet / "run" / "FAILED.json").exists()
    ):
        raise ValueError("opening outcome role is incomplete or has mismatched provenance")
    schedule = manifest.get("schedule")
    refs = manifest.get("cases")
    if type(schedule) is not list or type(refs) is not list or len(schedule) != len(refs):
        raise ValueError("opening role schedule/case references are incomplete")
    prepared = {}
    expected = {}
    for identity, ref in zip(schedule, refs, strict=True):
        if type(identity) is not list or len(identity) != 2 or type(ref) is not dict:
            raise ValueError("opening case identity is malformed")
        board, seat = identity
        case_key = (board, seat)
        if (
            case_key in prepared
            or ref.get("board_seed") != board
            or ref.get("focal_seat") != seat
            or ref.get("path") != f"cases/{board}-{seat}.json"
        ):
            raise ValueError("opening case reference is duplicate or mismatched")
        case = read_verified_json(packet / ref["path"], ref["sha256"])
        view = case.get("public_observation")
        menu = view.get("legal_actions") if type(view) is dict else None
        indices = case.get("candidate_indices")
        features = case.get("candidate_features")
        seeds = case.get("seed_pairs_hex")
        if (
            case.get("format") != "second-settlement-case/1"
            or case.get("role") != manifest["role"]
            or case.get("board_seed") != board
            or case.get("focal_seat") != seat
            or case.get("raw_index") != indices[0]
            or _digest(view) != case.get("public_observation_sha256")
            or _digest(menu) != case.get("ordered_menu_sha256")
            or _digest(case.get("public_prefix")) != case.get("public_prefix_sha256")
            or _digest(features) != case.get("candidate_features_sha256")
            or type(indices) is not list
            or type(menu) is not list
            or type(features) is not list
            or type(seeds) is not list
            or len(indices) != ref.get("candidate_count")
            or len(features) != len(indices)
            or len(seeds) != manifest.get("world_count")
            or len(set(indices)) != len(indices)
            or any(type(index) is not int or index not in range(len(menu)) for index in indices)
            or any(len(row) != len(FEATURE_COLUMNS) for row in features)
        ):
            raise ValueError("opening case public packet or candidate binding differs")
        targets = tuple(menu[index]["target"] for index in indices)
        wins = [[None] * len(seeds) for _ in indices]
        margins = [[None] * len(seeds) for _ in indices]
        prepared[case_key] = (case, tuple(indices), targets, features, seeds, wins, margins)
        for slot, pair in enumerate(seeds):
            if type(pair) is not list or len(pair) != 2:
                raise ValueError("opening world seed pair is malformed")
            for position, index in enumerate(indices):
                expected[(board, seat, slot, index)] = (case_key, position)
    game_refs = result.get("games")
    if type(game_refs) is not list or len(game_refs) != len(expected):
        raise ValueError("opening game journal count differs from frozen candidates")
    seen = set()
    for ref in game_refs:
        if type(ref) is not dict:
            raise ValueError("opening game journal reference is malformed")
        row = read_verified_json(packet / "run" / ref["path"], ref["sha256"])
        key = (
            row.get("board_seed"),
            row.get("focal_seat"),
            row.get("world_slot"),
            row.get("root_index"),
        )
        if key not in expected or key in seen:
            raise ValueError("opening game journal identity is missing or duplicated")
        seen.add(key)
        board, seat, slot, index = key
        case_key, position = expected[key]
        case, _, _, _, seeds, wins, margins = prepared[case_key]
        relative = f"games/{board}-{seat}-{slot}-{index}.json"
        outcome = row.get("outcome")
        if (
            ref.get("path") != relative
            or row.get("format") != "second-settlement-game/1"
            or row.get("role") != manifest["role"]
            or row.get("manifest_sha256") != manifest_sha256
            or row.get("public_observation_sha256") != case["public_observation_sha256"]
            or row.get("world_seed_hex") != seeds[slot][0]
            or row.get("chance_seed_hex") != seeds[slot][1]
            or type(outcome) is not dict
            or outcome.get("world_slot") != slot
            or outcome.get("root_index") != index
            or outcome.get("resolved") is not True
            or type(outcome.get("won")) is not bool
            or type(outcome.get("winner")) is not int
            or outcome["winner"] not in range(4)
            or outcome["won"] != (outcome["winner"] == seat)
            or type(outcome.get("focal_final_vp")) is not int
            or type(outcome.get("strongest_opponent_final_vp")) is not int
            or type(outcome.get("steps")) is not int
            or outcome["steps"] < 1
        ):
            raise ValueError("opening game journal outcome or pairing differs")
        wins[position][slot] = outcome["won"]
        margins[position][slot] = float(
            outcome["focal_final_vp"] - outcome["strongest_opponent_final_vp"]
        )
    if len(seen) != len(expected):
        raise ValueError("opening game journal omitted a frozen world/candidate")
    return tuple(
        OpeningCaseData(
            board,
            seat,
            indices,
            targets,
            tuple(tuple(float(value) for value in row) for row in features),
            tuple(tuple(value for value in row) for row in wins),
            tuple(tuple(value for value in row) for row in margins),
        )
        for (board, seat), (_, indices, targets, features, _, wins, margins) in prepared.items()
    )


@dataclass(frozen=True)
class OpeningCaseData:
    board_seed: int
    focal_seat: int
    indices: tuple[int, ...]
    targets: tuple[int, ...]
    features: tuple[tuple[float, ...], ...]
    wins: tuple[tuple[bool, ...], ...]
    margins: tuple[tuple[float, ...], ...]

    def __post_init__(self) -> None:
        count = len(self.indices)
        if (
            count < 2
            or len(set(self.indices)) != count
            or len(self.targets) != count
            or len(self.features) != count
            or len(self.wins) != count
            or len(self.margins) != count
        ):
            raise ValueError("paired opening case has inconsistent candidate rows")
        width = len(self.features[0])
        worlds = len(self.wins[0])
        if (
            width < 1
            or worlds < 1
            or any(len(row) != width for row in self.features)
            or any(len(row) != worlds for row in self.wins + self.margins)
            or any(
                not math.isfinite(value) for row in self.features + self.margins for value in row
            )
        ):
            raise ValueError("paired opening case has inconsistent feature/world rows")


def headroom(cases: tuple[OpeningCaseData, ...]) -> dict[str, int]:
    """Count roots where any matched alternative changes a terminal winner flag."""
    changed = [
        case
        for case in cases
        if any(
            candidate[slot] != case.wins[0][slot]
            for candidate in case.wins[1:]
            for slot in range(len(case.wins[0]))
        )
    ]
    return {
        "roots": len(changed),
        "boards": len({case.board_seed for case in changed}),
        "total_roots": len(cases),
    }


def shuffled_case_labels(case: OpeningCaseData, *, seed: int) -> OpeningCaseData:
    """Permute candidate identities within a root across all matched worlds."""
    key = f"second-settlement-shuffle/1|{seed}|{case.board_seed}|{case.focal_seat}"
    rng = random.Random(int.from_bytes(hashlib.sha256(key.encode("ascii")).digest(), "big"))
    order = list(range(len(case.indices)))
    rng.shuffle(order)
    if order == list(range(len(order))):
        order = order[1:] + order[:1]
    return replace(
        case,
        wins=tuple(case.wins[index] for index in order),
        margins=tuple(case.margins[index] for index in order),
    )


@dataclass(frozen=True)
class PairwiseModel:
    mean: tuple[float, ...]
    scale: tuple[float, ...]
    win_coef: tuple[float, ...]
    margin_coef: tuple[float, ...]

    def score(self, features: tuple[float, ...]) -> tuple[float, float]:
        if len(features) != len(self.mean):
            raise ValueError("opening feature width differs from fitted model")
        standardized = tuple(
            (value - center) / spread
            for value, center, spread in zip(features, self.mean, self.scale, strict=True)
        )
        return (
            sum(a * b for a, b in zip(self.win_coef, standardized, strict=True)),
            sum(a * b for a, b in zip(self.margin_coef, standardized, strict=True)),
        )


def fit_pairwise_model(cases: tuple[OpeningCaseData, ...], *, regularization: int) -> PairwiseModel:
    """Ridge fit of each candidate's matched-world contrast against raw."""
    if not cases or regularization not in (1, 10, 100):
        raise ValueError("opening fit requires cases and a frozen ridge penalty")
    width = len(cases[0].features[0])
    if any(len(case.features[0]) != width for case in cases):
        raise ValueError("opening feature widths disagree across roots")
    all_features = np.asarray([row for case in cases for row in case.features], dtype=np.float64)
    mean = all_features.mean(axis=0)
    scale = all_features.std(axis=0)
    scale[scale < 1e-12] = 1.0
    design = []
    wins = []
    margins = []
    for case in cases:
        raw_win = np.asarray(case.wins[0], dtype=np.float64)
        raw_margin = np.clip(np.asarray(case.margins[0], dtype=np.float64), -10, 10)
        for index in range(1, len(case.indices)):
            design.append((np.asarray(case.features[index]) - case.features[0]) / scale)
            wins.append(float((np.asarray(case.wins[index], dtype=np.float64) - raw_win).mean()))
            margin = np.clip(np.asarray(case.margins[index], dtype=np.float64), -10, 10)
            margins.append(float((margin - raw_margin).mean()))
    x = np.asarray(design, dtype=np.float64)
    gram = x.T @ x + regularization * np.eye(width)
    return PairwiseModel(
        tuple(mean.tolist()),
        tuple(scale.tolist()),
        tuple(np.linalg.solve(gram, x.T @ np.asarray(wins)).tolist()),
        tuple(np.linalg.solve(gram, x.T @ np.asarray(margins)).tolist()),
    )


def _chosen(case: OpeningCaseData, model: PairwiseModel) -> int:
    values = tuple(model.score(row) for row in case.features)
    best = max(
        range(len(values)),
        key=lambda index: (values[index][0], values[index][1], -case.targets[index]),
    )
    return best if best and values[best][0] - values[0][0] > 0.02 else 0


def leave_one_board_out(
    cases: tuple[OpeningCaseData, ...],
    *,
    regularization: int,
    shuffled_train_labels: bool = False,
    shuffle_seed: int = 20261106,
) -> dict:
    """Train on other boards, score true matched outcomes on each held-out board."""
    boards = sorted({case.board_seed for case in cases})
    if len(boards) < 2:
        raise ValueError("leave-one-board-out needs at least two independent boards")
    rows = []
    for board in boards:
        train = tuple(case for case in cases if case.board_seed != board)
        if shuffled_train_labels:
            train = tuple(shuffled_case_labels(case, seed=shuffle_seed) for case in train)
        model = fit_pairwise_model(train, regularization=regularization)
        heldout = tuple(case for case in cases if case.board_seed == board)
        contrasts = []
        margin_contrasts = []
        changes = 0
        for case in heldout:
            choice = _chosen(case, model)
            changes += choice != 0
            contrasts.extend(
                int(candidate) - int(raw)
                for candidate, raw in zip(case.wins[choice], case.wins[0], strict=True)
            )
            margin_contrasts.extend(
                candidate - raw
                for candidate, raw in zip(case.margins[choice], case.margins[0], strict=True)
            )
        rows.append(
            {
                "board_seed": board,
                "roots": len(heldout),
                "changed_roots": changes,
                "paired_net_wins": sum(contrasts),
                "paired_win_comparisons": len(contrasts),
                "mean_win_delta": sum(contrasts) / len(contrasts),
                "mean_margin_delta": sum(margin_contrasts) / len(margin_contrasts),
            }
        )
    return {
        "board_count": len(boards),
        "changed_roots": sum(row["changed_roots"] for row in rows),
        "paired_net_wins": sum(row["paired_net_wins"] for row in rows),
        "board_mean_win_delta": sum(row["mean_win_delta"] for row in rows) / len(rows),
        "board_mean_margin_delta": sum(row["mean_margin_delta"] for row in rows) / len(rows),
        "board_bootstrap_95_win_delta": board_bootstrap_95(
            tuple(row["mean_win_delta"] for row in rows)
        ),
        "boards": rows,
    }


def board_bootstrap_95(values: tuple[float, ...], *, seed: int = 20261106) -> tuple[float, float]:
    """Descriptive percentile interval over whole boards, never game rows."""
    if not values or any(not math.isfinite(value) for value in values):
        raise ValueError("bootstrap requires finite board-level values")
    data = np.asarray(values, dtype=np.float64)
    sample = np.random.default_rng(seed).integers(0, len(data), size=(20_000, len(data)))
    means = data[sample].mean(axis=1)
    lower, upper = np.quantile(means, (0.025, 0.975))
    return float(lower), float(upper)


def h_production_control(cases: tuple[OpeningCaseData, ...]) -> dict:
    """Rank the same candidate menu by the frozen public H-production column."""
    column = FEATURE_COLUMNS.index("candidate_h_score")
    chosen = []
    for case in cases:
        if len(case.features[0]) != len(FEATURE_COLUMNS):
            raise ValueError("H-production control requires the exact public feature schema")
        position = max(
            range(len(case.indices)),
            key=lambda index: (case.features[index][column], -case.targets[index]),
        )
        chosen.append((case, position))
    boards = sorted({case.board_seed for case in cases})
    board_rows = []
    for board in boards:
        selected = [(case, position) for case, position in chosen if case.board_seed == board]
        contrasts = [
            int(candidate) - int(raw)
            for case, position in selected
            for candidate, raw in zip(case.wins[position], case.wins[0], strict=True)
        ]
        board_rows.append(
            {
                "board_seed": board,
                "changed_roots": sum(position != 0 for _, position in selected),
                "paired_net_wins": sum(contrasts),
                "mean_win_delta": sum(contrasts) / len(contrasts),
            }
        )
    return {
        "changed_roots": sum(row["changed_roots"] for row in board_rows),
        "paired_net_wins": sum(row["paired_net_wins"] for row in board_rows),
        "board_mean_win_delta": sum(row["mean_win_delta"] for row in board_rows) / len(board_rows),
        "boards": board_rows,
    }


def feasibility_readout(cases: tuple[OpeningCaseData, ...]) -> dict:
    """Apply the prospectively frozen 8-board TRAIN feasibility gate."""
    boards = {case.board_seed for case in cases}
    if (
        len(cases) != 32
        or len(boards) != 8
        or any(len(case.indices) != 5 or len(case.wins[0]) != 4 for case in cases)
        or any(
            {case.focal_seat for case in cases if case.board_seed == board} != set(range(4))
            for board in boards
        )
    ):
        raise ValueError("TRAIN feasibility requires exactly 8 boards x 4 seats x 5 x 4")
    h = headroom(cases)
    learned = leave_one_board_out(cases, regularization=10)
    shuffled = leave_one_board_out(
        cases, regularization=10, shuffled_train_labels=True, shuffle_seed=20261106
    )
    production = h_production_control(cases)
    if h["roots"] < 8 or h["boards"] < 4:
        gate = "STOP_NO_HEADROOM"
    elif learned["changed_roots"] >= 4 and learned["paired_net_wins"] >= 0:
        gate = "CONTINUE_NORMAL"
    else:
        gate = "ESCALATE_TRAIN_FIT_ONCE"
    return {
        "format": "second-settlement-feasibility-readout/1",
        "training_regularization": 10,
        "minimum_predicted_win_gain": 0.02,
        "shuffled_label_seed": 20261106,
        "independent_unit": "logical_board",
        "headroom": h,
        "leave_one_board_out": learned,
        "within_root_shuffled_label_control": shuffled,
        "fixed_h_production_control": production,
        "gate": gate,
    }
