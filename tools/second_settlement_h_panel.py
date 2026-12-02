"""Public-input full games for the fresh second-settlement H panels."""

from __future__ import annotations

import math
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.second_settlement_outcome import (
    FrozenSecondSettlementValue,
    SecondSettlementOutcomePolicy,
    candidate_indices,
    public_features,
)
from colonist_rl.simulator import FourPlayerGame
from tools.second_settlement_counterfactual import _digest, write_exclusive_json

ARMS = ("raw", "learned", "H")
ROLE_BOARDS = {
    "H_PILOT": range(157650064, 157650080),
    "H_CONFIRMATION": range(157650080, 157650176),
}


def panel_schedule(role: str) -> tuple[tuple[int, int, str], ...]:
    if role not in ROLE_BOARDS:
        raise ValueError("unknown fresh second-settlement H panel role")
    return tuple(
        (board, seat, arm) for board in ROLE_BOARDS[role] for seat in range(4) for arm in ARMS
    )


@dataclass(frozen=True)
class HGameOutcome:
    board_seed: int
    focal_seat: int
    arm: str
    winner: int
    won: bool
    focal_final_vp: int
    strongest_opponent_final_vp: int
    steps: int
    root_sha256: str
    root_public_sha256: str
    raw_index: int
    selected_index: int
    changed_second_root: bool
    selection_seconds: float
    resolved: bool


def run_h_game(
    board_seed: int,
    focal_seat: int,
    arm: str,
    *,
    model: FrozenSecondSettlementValue | None,
    deadline: float | None,
    on_public_root: Callable[[dict], str],
) -> HGameOutcome:
    """Reset one board/seat/arm; every policy gets only its current Observation."""
    if (
        type(board_seed) is not int
        or board_seed < 0
        or type(focal_seat) is not int
        or focal_seat not in range(4)
        or arm not in ARMS
        or (arm == "learned" and not isinstance(model, FrozenSecondSettlementValue))
        or not callable(on_public_root)
        or (deadline is not None and not math.isfinite(deadline))
    ):
        raise ValueError("invalid second-settlement H game identity or policy")
    game = FourPlayerGame(max_steps=20_000)
    view = game.reset(seed=board_seed)
    policies = {seat: HeuristicPolicy(board_seed + seat) for seat in range(4) if seat != focal_seat}
    focal = (
        HeuristicPolicy(board_seed + focal_seat)
        if arm == "H"
        else SecondSettlementOutcomePolicy(model)
        if arm == "learned"
        else PublicTurnPlannerPolicy()
    )
    policies[focal_seat] = focal
    root_info = None
    steps = 0
    while True:
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError("H panel deadline expired before policy selection")
        own_second = (
            view.player_id == focal_seat
            and view.context.kind == "BUILD_INITIAL_SETTLEMENT"
            and sum(building.owner == focal_seat for building in view.buildings) == 1
        )
        if own_second:
            if root_info is not None:
                raise ValueError("focal second-settlement root occurred twice")
            raw_started = time.perf_counter() if arm == "raw" else None
            raw_plan = PublicTurnPlannerPolicy().plan(view)
            raw_latency = time.perf_counter() - raw_started if raw_started is not None else None
            raw_index = raw_plan.root_index
            indices = candidate_indices(view, raw_index)
            if arm == "raw":
                action = raw_plan.first_action
                latency = raw_latency
            else:
                started = time.perf_counter()
                action = focal.act(view)
                latency = time.perf_counter() - started
            selected_index = next(
                (index for index, legal in enumerate(view.legal_actions) if action is legal), None
            )
            if selected_index is None or (arm == "learned" and selected_index not in indices):
                raise ValueError("H panel selected outside the original legal candidate menu")
            observation = asdict(view)
            packet = {
                "format": "second-settlement-h-public-root/1",
                "board_seed": board_seed,
                "focal_seat": focal_seat,
                "arm": arm,
                "public_observation": observation,
                "public_observation_sha256": _digest(observation),
                "ordered_menu_sha256": _digest([asdict(a) for a in view.legal_actions]),
                "candidate_indices": list(indices),
                "candidate_features": [
                    list(public_features(view, view.legal_actions[index])) for index in indices
                ],
                "raw_index": raw_index,
                "selected_index": selected_index,
                "selection_seconds": latency,
            }
            root_sha = on_public_root(packet)
            if re.fullmatch(r"[0-9a-f]{64}", root_sha) is None:
                raise ValueError("public root callback must return its SHA-256")
            root_info = (
                root_sha,
                packet["public_observation_sha256"],
                raw_index,
                selected_index,
                latency,
            )
        else:
            action = policies[view.player_id].act(view)
        if not any(action is legal for legal in view.legal_actions):
            raise ValueError("H panel policy returned an action outside its current legal menu")
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError("H panel deadline expired after policy selection")
        result = game.step(action)
        steps += 1
        if result.terminated or result.truncated:
            break
        view = result.observation
    if result.truncated or not result.terminated or result.winner is None or root_info is None:
        raise ValueError("H panel game did not resolve after its focal second settlement")
    points = game._actual_vp()
    root_sha, public_sha, raw_index, selected_index, latency = root_info
    return HGameOutcome(
        board_seed,
        focal_seat,
        arm,
        result.winner,
        result.winner == focal_seat,
        points[focal_seat],
        max(points[seat] for seat in range(4) if seat != focal_seat),
        steps,
        root_sha,
        public_sha,
        raw_index,
        selected_index,
        arm == "learned" and selected_index != raw_index,
        latency,
        True,
    )


def run_panel_journals(
    output: Path,
    *,
    role: str,
    schedule: tuple[tuple[int, int, str], ...],
    model: FrozenSecondSettlementValue | None,
    manifest_sha256: str,
    deadline_seconds: float,
    model_sha256: str | None = None,
    prior_gate_sha256: str | None = None,
) -> dict:
    """Append each complete game and public second root, then seal one result."""
    if (
        role not in ROLE_BOARDS
        or not schedule
        or len(schedule) != len(set(schedule))
        or re.fullmatch(r"[0-9a-f]{64}", manifest_sha256) is None
        or not math.isfinite(deadline_seconds)
        or deadline_seconds <= 0
    ):
        raise ValueError("invalid frozen H panel schedule, manifest, or deadline")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    (output / "games").mkdir()
    (output / "public-roots").mkdir()
    started = time.monotonic()
    deadline = started + deadline_seconds
    write_exclusive_json(
        output / "RUN-INTENT.json",
        {
            "format": "second-settlement-h-run-intent/1",
            "role": role,
            "manifest_sha256": manifest_sha256,
            "model_sha256": model_sha256,
            "prior_gate_sha256": prior_gate_sha256,
            "planned_games": len(schedule),
            "deadline_seconds": deadline_seconds,
            "worker_count": 1,
            "domestic_offers": False,
        },
    )
    games: list[dict] = []
    roots: list[dict] = []
    raw_roots = {}
    current = None
    try:
        for board, seat, arm in schedule:
            current = (board, seat, arm)
            if time.monotonic() >= deadline:
                raise TimeoutError("H panel deadline expired before game")
            observed_root = None

            def save_root(
                packet: dict,
                *,
                expected: tuple[int, int, str] = (board, seat, arm),
                relative: str = f"public-roots/{board}-{seat}-{arm}.json",
            ) -> str:
                nonlocal observed_root
                if (
                    observed_root is not None
                    or (packet.get("board_seed"), packet.get("focal_seat"), packet.get("arm"))
                    != expected
                ):
                    raise ValueError("H panel public root identity differs from scheduled game")
                sha = write_exclusive_json(output / relative, packet)
                observed_root = (relative, sha)
                roots.append({"path": relative, "sha256": sha})
                return sha

            outcome = run_h_game(
                board, seat, arm, model=model, deadline=deadline, on_public_root=save_root
            )
            if time.monotonic() >= deadline:
                raise TimeoutError("H panel deadline expired after complete game")
            if (
                observed_root is None
                or outcome.root_sha256 != observed_root[1]
                or (outcome.board_seed, outcome.focal_seat, outcome.arm) != current
                or not outcome.resolved
            ):
                raise ValueError("H panel game or public root identity differs")
            if arm == "raw":
                raw_roots[(board, seat)] = (outcome.root_public_sha256, outcome.raw_index)
            elif arm == "learned" and raw_roots.get((board, seat)) != (
                outcome.root_public_sha256,
                outcome.raw_index,
            ):
                raise ValueError("raw and learned arms did not share the exact public setup root")
            relative = f"games/{board}-{seat}-{arm}.json"
            sha = write_exclusive_json(
                output / relative,
                {
                    "format": "second-settlement-h-game/1",
                    "role": role,
                    "manifest_sha256": manifest_sha256,
                    "model_sha256": model_sha256,
                    "prior_gate_sha256": prior_gate_sha256,
                    "public_root_path": observed_root[0],
                    "public_root_sha256": observed_root[1],
                    "outcome": asdict(outcome),
                },
            )
            games.append({"path": relative, "sha256": sha})
        if len(games) != len(schedule):
            raise ValueError("H panel completed an unexpected number of games")
    except BaseException as exc:
        write_exclusive_json(
            output / "FAILED.json",
            {
                "format": "second-settlement-h-failure/1",
                "role": role,
                "manifest_sha256": manifest_sha256,
                "planned_games": len(schedule),
                "completed_games": len(games),
                "games": games,
                "public_roots": roots,
                "current": current,
                "elapsed_seconds": time.monotonic() - started,
                "exception_type": type(exc).__name__,
                "error": str(exc),
            },
        )
        raise
    result = {
        "format": "second-settlement-h-result/1",
        "role": role,
        "manifest_sha256": manifest_sha256,
        "model_sha256": model_sha256,
        "prior_gate_sha256": prior_gate_sha256,
        "planned_games": len(schedule),
        "completed_games": len(games),
        "games": games,
        "public_roots": roots,
        "elapsed_seconds": time.monotonic() - started,
    }
    write_exclusive_json(output / "RESULT.json", result)
    return result
