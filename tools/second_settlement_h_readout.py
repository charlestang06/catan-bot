"""Board-unit strength gates for the sealed full-game second-settlement H panels."""

from __future__ import annotations

import hashlib
import math
from dataclasses import asdict, fields
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.second_settlement_outcome import candidate_indices, public_features
from tools.second_settlement_counterfactual import _digest, read_verified_json, write_exclusive_json
from tools.second_settlement_h_panel import ARMS, HGameOutcome, panel_schedule


def _validated_panel(
    role: str, outcomes: tuple[HGameOutcome, ...]
) -> tuple[dict[tuple[int, int, str], HGameOutcome], tuple[dict, ...]]:
    schedule = panel_schedule(role)
    if len(outcomes) != len(schedule):
        raise ValueError("H panel schedule is incomplete")
    by_key = {}
    for row in outcomes:
        if not isinstance(row, HGameOutcome):
            raise TypeError("H panel outcome has an invalid type")
        key = (row.board_seed, row.focal_seat, row.arm)
        if key in by_key:
            raise ValueError("H panel schedule has duplicate outcomes")
        if (
            not row.resolved
            or row.winner not in range(4)
            or row.won != (row.winner == row.focal_seat)
            or type(row.focal_final_vp) is not int
            or row.focal_final_vp < 0
            or type(row.strongest_opponent_final_vp) is not int
            or row.strongest_opponent_final_vp < 0
            or type(row.steps) is not int
            or not 0 < row.steps <= 20_000
            or not math.isfinite(row.selection_seconds)
            or row.selection_seconds < 0
            or row.changed_second_root
            != (row.arm == "learned" and row.selected_index != row.raw_index)
            or (row.arm == "raw" and row.selected_index != row.raw_index)
        ):
            raise ValueError("H panel outcome is unresolved or malformed")
        by_key[key] = row
    if set(by_key) != set(schedule):
        raise ValueError("H panel schedule differs from its fresh role")
    boards = []
    for board in sorted({board for board, _, _ in schedule}):
        rows = [by_key[(board, seat, arm)] for seat in range(4) for arm in ARMS]
        boards.append(
            {
                "board_seed": board,
                "wins": {arm: sum(row.won for row in rows if row.arm == arm) for arm in ARMS},
                "mean_final_vp": {
                    arm: sum(row.focal_final_vp for row in rows if row.arm == arm) / 4
                    for arm in ARMS
                },
                "changed_second_roots": sum(row.changed_second_root for row in rows),
            }
        )
    return by_key, tuple(boards)


def score_h_pilot(outcomes: tuple[HGameOutcome, ...], *, blind_audit: dict) -> dict:
    """Apply the frozen 64-game-per-arm pilot gate after every changed root is reviewed."""
    _, boards = _validated_panel("H_PILOT", outcomes)
    changed = sum(board["changed_second_roots"] for board in boards)
    if (
        type(blind_audit) is not dict
        or type(blind_audit.get("passed")) is not bool
        or blind_audit.get("reviewed_case_count") != changed
    ):
        raise ValueError("H pilot blind audit is incomplete or differs from changed roots")
    wins = {arm: sum(board["wins"][arm] for board in boards) for arm in ARMS}
    mean_vp = {
        arm: sum(board["mean_final_vp"][arm] for board in boards) / len(boards) for arm in ARMS
    }
    raw_gain = wins["learned"] - wins["raw"]
    h_gain = wins["learned"] - wins["H"]
    vp_delta = mean_vp["learned"] - mean_vp["raw"]
    gate = (
        "OPEN_H_CONFIRMATION"
        if raw_gain >= 4 and h_gain >= 4 and vp_delta >= -0.1 and blind_audit["passed"]
        else "STOP_H_PILOT"
    )
    return {
        "format": "second-settlement-h-pilot/1",
        "independent_unit": "logical_board",
        "board_count": len(boards),
        "planned_games": 192,
        "completed_games": 192,
        "games_per_arm": 64,
        "wins": wins,
        "win_rates": {arm: wins[arm] / 64 for arm in ARMS},
        "mean_final_vp": mean_vp,
        "learned_minus_raw_wins": raw_gain,
        "learned_minus_H_wins": h_gain,
        "learned_minus_raw_mean_final_vp": vp_delta,
        "changed_second_roots": changed,
        "blind_audit_passed": blind_audit["passed"],
        "blind_audit_reviewed_case_count": changed,
        "boards": list(boards),
        "gate": gate,
    }


def score_h_confirmation(outcomes: tuple[HGameOutcome, ...]) -> dict:
    """Apply the frozen practical, simultaneous board-bootstrap and latency gates."""
    by_key, boards = _validated_panel("H_CONFIRMATION", outcomes)
    wins = {arm: sum(board["wins"][arm] for board in boards) for arm in ARMS}
    win_rates = {arm: wins[arm] / 384 for arm in ARMS}
    mean_vp = {
        arm: sum(board["mean_final_vp"][arm] for board in boards) / len(boards) for arm in ARMS
    }
    board_differences = np.asarray(
        [
            [
                (board["wins"]["learned"] - board["wins"]["raw"]) / 4,
                (board["wins"]["learned"] - board["wins"]["H"]) / 4,
            ]
            for board in boards
        ],
        dtype=np.float64,
    )
    observed = board_differences.mean(axis=0)
    draws = np.random.default_rng(20261106).integers(0, len(boards), size=(20_000, len(boards)))
    sampled = board_differences[draws].mean(axis=1)
    max_downward_error = np.max(observed[None, :] - sampled, axis=1)
    simultaneous_offset = float(np.quantile(max_downward_error, 0.95))
    lower = {
        "raw": float(observed[0] - simultaneous_offset),
        "H": float(observed[1] - simultaneous_offset),
    }
    learned_latencies = sorted(
        by_key[(board, seat, "learned")].selection_seconds
        for board in range(157650080, 157650176)
        for seat in range(4)
    )
    p95 = learned_latencies[math.ceil(0.95 * len(learned_latencies)) - 1]
    max_latency = learned_latencies[-1]
    practical = all(win_rates["learned"] - win_rates[control] >= 0.08 for control in ("raw", "H"))
    gate = (
        "NOMINATE_MODEL_AND_OPEN_NATIVE"
        if practical
        and all(value > 0 for value in lower.values())
        and p95 <= 0.25
        and max_latency <= 2.0
        else "STOP_H_CONFIRMATION"
    )
    return {
        "format": "second-settlement-h-confirmation/1",
        "independent_unit": "logical_board",
        "board_count": len(boards),
        "planned_games": 1152,
        "completed_games": 1152,
        "games_per_arm": 384,
        "wins": wins,
        "win_rates": win_rates,
        "mean_final_vp": mean_vp,
        "learned_minus_raw_win_rate": float(observed[0]),
        "learned_minus_H_win_rate": float(observed[1]),
        "simultaneous_board_bootstrap_lower": lower,
        "simultaneous_bootstrap_method": "one-sided-basic-max-downward-error",
        "simultaneous_bootstrap_resamples": 20_000,
        "simultaneous_bootstrap_seed": 20261106,
        "learned_selection_p95_seconds": p95,
        "learned_selection_max_seconds": max_latency,
        "learned_selection_p95_method": "nearest-rank",
        "changed_second_roots": sum(board["changed_second_roots"] for board in boards),
        "boards": list(boards),
        "gate": gate,
    }


def _read_public_root(path: Path, board: int, seat: int, arm: str) -> tuple[dict, str]:
    source = path.read_bytes()
    sha = hashlib.sha256(source).hexdigest()
    root = read_verified_json(path, sha)
    expected_keys = {
        "format",
        "board_seed",
        "focal_seat",
        "arm",
        "public_observation",
        "public_observation_sha256",
        "ordered_menu_sha256",
        "candidate_indices",
        "candidate_features",
        "raw_index",
        "selected_index",
        "selection_seconds",
    }
    if type(root) is not dict or set(root) != expected_keys:
        raise ValueError("H public root has unexpected or hidden fields")
    body = root.get("public_observation")
    if type(body) is not dict:
        raise ValueError("H public root lacks a public observation")
    view = view_from_dict({"format": "colonist-rl.observation", "version": 1, "observation": body})
    menu = body.get("legal_actions")
    indices = root.get("candidate_indices")
    raw = root.get("raw_index")
    selected = root.get("selected_index")
    if (
        root.get("format") != "second-settlement-h-public-root/1"
        or _digest(asdict(view)) != _digest(body)
        or (root.get("board_seed"), root.get("focal_seat"), root.get("arm")) != (board, seat, arm)
        or view.player_id != seat
        or view.context.kind != "BUILD_INITIAL_SETTLEMENT"
        or sum(building.owner == seat for building in view.buildings) != 1
        or root.get("public_observation_sha256") != _digest(body)
        or root.get("ordered_menu_sha256") != _digest(menu)
        or type(indices) is not list
        or not indices
        or indices[0] != raw
        or type(selected) is not int
        or selected not in range(len(view.legal_actions))
        or (arm == "raw" and selected != raw)
        or (arm == "learned" and selected not in indices)
        or not math.isfinite(root.get("selection_seconds", float("nan")))
        or root["selection_seconds"] < 0
    ):
        raise ValueError("H public root identity, menu, or selection differs")
    if tuple(indices) != candidate_indices(view, raw) or root.get("candidate_features") != [
        list(public_features(view, view.legal_actions[index])) for index in indices
    ]:
        raise ValueError("H public root candidate features differ from the public observation")
    return root, sha


def load_verified_h_panel(
    packet: Path, *, manifest_sha256: str, result_sha256: str
) -> tuple[HGameOutcome, ...]:
    """Read only a complete byte-verified role with every public root and terminal game."""
    packet = Path(packet)
    manifest = read_verified_json(packet / "MANIFEST.json", manifest_sha256)
    role = manifest.get("role")
    schedule = panel_schedule(role)
    result = read_verified_json(packet / "run" / "RESULT.json", result_sha256)
    intent_path = packet / "run" / "RUN-INTENT.json"
    intent_sha = hashlib.sha256(intent_path.read_bytes()).hexdigest()
    intent = read_verified_json(intent_path, intent_sha)
    if (
        manifest.get("format") != "second-settlement-h-panel/1"
        or manifest.get("schedule") != [list(identity) for identity in schedule]
        or manifest.get("planned_games") != len(schedule)
        or result.get("format") != "second-settlement-h-result/1"
        or result.get("role") != role
        or result.get("manifest_sha256") != manifest_sha256
        or result.get("model_sha256") != manifest.get("model_sha256")
        or result.get("prior_gate_sha256") != manifest.get("prior_gate_sha256")
        or result.get("planned_games") != len(schedule)
        or result.get("completed_games") != len(schedule)
        or intent.get("format") != "second-settlement-h-run-intent/1"
        or intent.get("role") != role
        or intent.get("manifest_sha256") != manifest_sha256
        or intent.get("model_sha256") != manifest.get("model_sha256")
        or intent.get("prior_gate_sha256") != manifest.get("prior_gate_sha256")
        or intent.get("planned_games") != len(schedule)
        or intent.get("worker_count") != 1
        or intent.get("domestic_offers") is not False
        or (packet / "run" / "FAILED.json").exists()
    ):
        raise ValueError("H panel manifest, intent, or result is incomplete or mismatched")
    game_refs = result.get("games")
    root_refs = result.get("public_roots")
    if (
        type(game_refs) is not list
        or type(root_refs) is not list
        or len(game_refs) != len(schedule)
        or len(root_refs) != len(schedule)
    ):
        raise ValueError("H panel result omitted game or public-root journals")
    outcomes = []
    public_pair = {}
    outcome_fields = {field.name for field in fields(HGameOutcome)}
    for (board, seat, arm), game_ref, root_ref in zip(schedule, game_refs, root_refs, strict=True):
        expected_game = f"games/{board}-{seat}-{arm}.json"
        expected_root = f"public-roots/{board}-{seat}-{arm}.json"
        if (
            type(game_ref) is not dict
            or type(root_ref) is not dict
            or game_ref.get("path") != expected_game
            or root_ref.get("path") != expected_root
        ):
            raise ValueError("H panel journal paths differ from the fresh schedule")
        root, root_sha = _read_public_root(packet / "run" / expected_root, board, seat, arm)
        if root_sha != root_ref.get("sha256"):
            raise ValueError("H panel public-root SHA-256 differs from result")
        game = read_verified_json(packet / "run" / expected_game, game_ref["sha256"])
        outcome = game.get("outcome")
        if (
            game.get("format") != "second-settlement-h-game/1"
            or game.get("role") != role
            or game.get("manifest_sha256") != manifest_sha256
            or game.get("model_sha256") != manifest.get("model_sha256")
            or game.get("prior_gate_sha256") != manifest.get("prior_gate_sha256")
            or game.get("public_root_path") != expected_root
            or game.get("public_root_sha256") != root_sha
            or type(outcome) is not dict
            or set(outcome) != outcome_fields
            or (outcome.get("board_seed"), outcome.get("focal_seat"), outcome.get("arm"))
            != (board, seat, arm)
            or outcome.get("root_sha256") != root_sha
            or outcome.get("root_public_sha256") != root["public_observation_sha256"]
            or outcome.get("raw_index") != root["raw_index"]
            or outcome.get("selected_index") != root["selected_index"]
            or outcome.get("selection_seconds") != root["selection_seconds"]
            or outcome.get("resolved") is not True
            or type(outcome.get("won")) is not bool
            or type(outcome.get("winner")) is not int
            or outcome["winner"] not in range(4)
            or outcome["won"] != (outcome["winner"] == seat)
            or type(outcome.get("focal_final_vp")) is not int
            or type(outcome.get("strongest_opponent_final_vp")) is not int
            or type(outcome.get("steps")) is not int
            or not 0 < outcome["steps"] <= 20_000
            or type(outcome.get("changed_second_root")) is not bool
            or outcome["changed_second_root"]
            != (arm == "learned" and root["selected_index"] != root["raw_index"])
        ):
            raise ValueError("H panel game outcome differs from its exact public root")
        if arm == "raw":
            public_pair[(board, seat)] = (
                root["public_observation_sha256"],
                root["raw_index"],
            )
        elif arm == "learned" and public_pair.get((board, seat)) != (
            root["public_observation_sha256"],
            root["raw_index"],
        ):
            raise ValueError("H panel raw and learned public setup roots differ")
        outcomes.append(HGameOutcome(**outcome))
    return tuple(outcomes)


def _pilot_public_pairs(packet: Path, manifest_sha256: str):
    manifest = read_verified_json(packet / "MANIFEST.json", manifest_sha256)
    schedule = panel_schedule("H_PILOT")
    if (
        manifest.get("format") != "second-settlement-h-panel/1"
        or manifest.get("role") != "H_PILOT"
        or manifest.get("schedule") != [list(identity) for identity in schedule]
        or manifest.get("planned_games") != len(schedule)
    ):
        raise ValueError("H pilot public root manifest differs from the frozen schedule")
    pairs = []
    for board, seat, arm in schedule:
        if arm != "raw":
            continue
        raw, raw_sha = _read_public_root(
            packet / "run" / "public-roots" / f"{board}-{seat}-raw.json", board, seat, "raw"
        )
        learned, learned_sha = _read_public_root(
            packet / "run" / "public-roots" / f"{board}-{seat}-learned.json",
            board,
            seat,
            "learned",
        )
        if (
            raw["public_observation_sha256"] != learned["public_observation_sha256"]
            or raw["raw_index"] != learned["raw_index"]
            or raw["candidate_indices"] != learned["candidate_indices"]
            or raw["candidate_features"] != learned["candidate_features"]
        ):
            raise ValueError("H pilot raw and learned public roots differ before second choice")
        pairs.append((board, seat, raw, raw_sha, learned, learned_sha))
    return pairs


def _build_blind_packet(packet: Path, manifest_sha256: str) -> tuple[dict, dict[str, str]]:
    pairs = _pilot_public_pairs(packet, manifest_sha256)
    source_digests = []
    cases = []
    learned_options = {}
    for board, seat, raw, raw_sha, learned, learned_sha in pairs:
        source_digests.append([raw_sha, learned_sha])
        if learned["selected_index"] == raw["raw_index"]:
            continue
        material = f"{manifest_sha256}|{board}|{seat}|{learned_sha}".encode("ascii")
        token = hashlib.sha256(material).hexdigest()[:24]
        if token in learned_options:
            raise ValueError("H pilot blind case token collision")
        swapped = hashlib.sha256(material + b"|swap").digest()[0] & 1
        options = (
            {"A": learned["selected_index"], "B": raw["raw_index"]}
            if swapped
            else {"A": raw["raw_index"], "B": learned["selected_index"]}
        )
        learned_options[token] = "A" if options["A"] == learned["selected_index"] else "B"
        cases.append(
            {
                "case_token": token,
                "public_observation": raw["public_observation"],
                "public_observation_sha256": raw["public_observation_sha256"],
                "ordered_menu_sha256": raw["ordered_menu_sha256"],
                "candidate_indices": raw["candidate_indices"],
                "candidate_features": raw["candidate_features"],
                "options": options,
            }
        )
    return (
        {
            "format": "second-settlement-h-blind-packet/1",
            "role": "H_PILOT",
            "manifest_sha256": manifest_sha256,
            "source_public_root_pairs_sha256": _digest(source_digests),
            "review_prompt": "For each public board, record any option with an obvious public error; no outcome is shown.",
            "cases": cases,
        },
        learned_options,
    )


def freeze_h_blind_packet(packet: Path, *, manifest_sha256: str) -> str:
    """Seal anonymized A/B choices using only public-root journals, not results."""
    packet = Path(packet)
    body, _ = _build_blind_packet(packet, manifest_sha256)
    return write_exclusive_json(packet / "H-PILOT-BLIND.json", body)


def verify_h_blind_audit(
    packet: Path, *, manifest_sha256: str, blind_sha256: str, audit_sha256: str
) -> dict:
    """Bind a complete human A/B review to public roots before opening confirmation."""
    packet = Path(packet)
    expected, learned_options = _build_blind_packet(packet, manifest_sha256)
    blind = read_verified_json(packet / "H-PILOT-BLIND.json", blind_sha256)
    audit = read_verified_json(packet / "H-PILOT-AUDIT.json", audit_sha256)
    if blind != expected:
        raise ValueError("H pilot blind packet differs from its public-only roots")
    if (
        audit.get("format") != "second-settlement-h-blind-review/1"
        or audit.get("blind_packet_sha256") != blind_sha256
        or audit.get("blind_to_outcomes") is not True
        or type(audit.get("reviewer")) is not str
        or not audit["reviewer"].strip()
        or type(audit.get("reviews")) is not list
        or len(audit["reviews"]) != len(blind["cases"])
    ):
        raise ValueError("H pilot blind review is incomplete or not outcome-blind")
    seen = set()
    learned_errors = 0
    for row in audit["reviews"]:
        if type(row) is not dict:
            raise ValueError("H pilot blind review row is malformed")
        token = row.get("case_token")
        flagged = row.get("obvious_error_options")
        if (
            token not in learned_options
            or token in seen
            or type(flagged) is not list
            or len(flagged) != len(set(flagged))
            or any(option not in ("A", "B") for option in flagged)
            or type(row.get("notes")) is not str
            or not row["notes"].strip()
        ):
            raise ValueError("H pilot blind review omits or duplicates a public choice")
        seen.add(token)
        learned_errors += learned_options[token] in flagged
    if seen != set(learned_options):
        raise ValueError("H pilot blind review omitted a changed root")
    return {
        "passed": learned_errors == 0,
        "reviewed_case_count": len(seen),
        "learned_error_count": learned_errors,
    }
