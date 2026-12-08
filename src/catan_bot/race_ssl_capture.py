"""Collect public, corrected-engine trajectories for the SSL study."""

from __future__ import annotations

import gzip
import hashlib
import json
import random
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import torch

from .adapters.observation_io import observation_to_dict, view_from_dict
from .opponents import HeuristicPolicy
from .public_turn_planner import PublicTurnPlannerPolicy
from .race_ssl import (
    ForecastRow,
    ForecastTargets,
    forecast_targets,
    nominate_contested_site,
    post_roll_decision,
    public_forecast_view,
)
from .simulator import corrected_game, require_corrected_game
from .training import load_checkpoint

PARENT_SHA256 = "b3aae32ac36dc55f8ae26ec4676cc289243a6c540b959e1f8aa9786e5ddd0258"
TRAIN_BOARDS = tuple(range(168520000, 168520032))
DEV_BOARDS = tuple(range(168520100, 168520108))


@dataclass(frozen=True)
class Episode:
    board_seed: int
    seat: int
    arm: str
    terminated: bool
    winner: int | None
    rows: tuple[ForecastRow, ...]
    audit: tuple[dict, ...] = ()


def load_frozen_parent(path: str | Path):
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != PARENT_SHA256:
        raise ValueError("frozen student SHA-256 mismatch")
    policy, _ = load_checkpoint(path)
    return policy.eval()


def _row_to_dict(row: ForecastRow) -> dict:
    return {
        "observation": observation_to_dict(row.view),
        "action_index": row.action_index,
        "site": row.site,
        "targets": asdict(row.targets) if row.targets else None,
    }


def write_episode(path: Path, episode: Episode) -> None:
    data = {
        "schema_version": 1,
        "board_seed": episode.board_seed,
        "seat": episode.seat,
        "arm": episode.arm,
        "terminated": episode.terminated,
        "winner": episode.winner,
        "rows": [_row_to_dict(row) for row in episode.rows],
        "audit": list(episode.audit),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    compressed = gzip.compress(
        json.dumps(data, separators=(",", ":"), allow_nan=False).encode(), compresslevel=1, mtime=0
    )
    temp.write_bytes(compressed)
    temp.replace(path)


def read_episode(path: Path) -> Episode:
    data = json.loads(gzip.decompress(Path(path).read_bytes()))
    if data.get("schema_version") != 1:
        raise ValueError("unsupported forecast episode schema")
    rows = tuple(
        ForecastRow(
            view_from_dict(row["observation"]),
            row["action_index"],
            row["site"],
            ForecastTargets(**row["targets"]) if row["targets"] is not None else None,
        )
        for row in data["rows"]
    )
    if any(row.view.player_id != data["seat"] for row in rows):
        raise ValueError("episode rows do not belong to the focal seat")
    return Episode(
        data["board_seed"],
        data["seat"],
        data["arm"],
        data["terminated"],
        data["winner"],
        rows,
        tuple(data.get("audit", ())),
    )


def _legal_index(view, action) -> int:
    for i, candidate in enumerate(view.legal_actions):
        if candidate is action:
            return i
    raise ValueError("focal policy did not return the original legal-menu action")


def _public_score(view) -> tuple[int, tuple[int, ...]]:
    return view.context.version, tuple(p.victory_points for p in view.players)


def _branch_outcome(env, opponents, root, seed: int) -> ForecastTargets:
    branch = deepcopy(env)
    opponent_copies = deepcopy(opponents)
    branch._rng_state = random.Random(seed).getstate()
    raw = PublicTurnPlannerPolicy()
    result = branch.step(root.action)
    scores = [_public_score(result.observation)]
    rows = [root]
    while not (result.terminated or result.truncated):
        view = result.observation
        if view.player_id == root.view.player_id:
            view = public_forecast_view(view)
            if (
                post_roll_decision(view)
                and view.context.turn_number > root.view.context.turn_number
            ):
                # This is the observation boundary. No action on this turn is executed here.
                rows.append(ForecastRow(view, 0, None))
                break
            action = raw.act(view)
        else:
            action = opponent_copies[view.player_id].act(view)
        result = branch.step(action)
        scores.append(_public_score(result.observation))
    return forecast_targets(
        tuple(rows), tuple(scores), terminated=result.terminated, winner=result.winner
    )[0]


def _audit_candidates(view, raw_action) -> tuple[int, int] | None:
    if not post_roll_decision(view) or view.context.turn_number < 16:
        return None
    end = next(i for i, action in enumerate(view.legal_actions) if action.kind == "END_TURN")
    trades = [
        (i, action)
        for i, action in enumerate(view.legal_actions)
        if action.kind == "MARITIME_TRADE"
    ]
    if not trades:
        return None
    raw = next((i for i, action in trades if action is raw_action), None)
    if raw is not None:
        return raw, end

    def gap(hand):
        return min(
            sum(max(0, cost - n) for n, cost in zip(hand, recipe, strict=True))
            for recipe in ((1, 1, 1, 1, 0), (0, 0, 0, 2, 3))
        )

    best, _ = min(
        trades,
        key=lambda pair: (
            gap(
                tuple(
                    h - g + r
                    for h, g, r in zip(view.hand, pair[1].give, pair[1].receive, strict=True)
                )
            ),
            pair[0],
        ),
    )
    return best, end


def _branch_audit(env, opponents, row, indices, board_seed):
    records = []
    for index in indices:
        root = replace(row, action_index=index)
        results = []
        for replicate in range(4):
            seed = (board_seed << 8) + replicate
            results.append(asdict(_branch_outcome(env, opponents, root, seed)))
        records.append({"action_index": index, "outcomes": results})
    return {"version": row.view.context.version, "alternatives": records}


@torch.inference_mode()
def capture_episode(
    board_seed: int,
    seat: int,
    arm: str,
    *,
    parent=None,
    max_steps: int = 20_000,
    audit: bool = False,
) -> Episode:
    if arm not in {"raw", "student"} or (arm == "student" and parent is None):
        raise ValueError("student arm requires the frozen parent policy")
    env = corrected_game(max_steps=max_steps)
    view = env.reset(seed=board_seed)
    require_corrected_game(env)
    opponents = {i: HeuristicPolicy(board_seed + 31 + i) for i in range(4) if i != seat}
    raw = PublicTurnPlannerPolicy() if arm == "raw" else None
    rows, snapshots, audits = [], [], []
    memory = None
    while True:
        if view.player_id == seat:
            public = public_forecast_view(view)
            if arm == "raw":
                action = raw.act(public)
            else:
                action, memory = parent.act(public, memory, deterministic=True)
            index = _legal_index(public, action)
            row = ForecastRow(public, index, nominate_contested_site(public))
            rows.append(row)
            if audit and not audits and (indices := _audit_candidates(public, action)):
                audits.append(_branch_audit(env, opponents, row, indices, board_seed))
        else:
            action = opponents[view.player_id].act(view)
        result = env.step(action)
        view = result.observation
        snapshots.append(_public_score(view))
        if result.terminated or result.truncated:
            break
    targets = forecast_targets(
        tuple(rows), tuple(snapshots), terminated=result.terminated, winner=result.winner
    )
    return Episode(
        board_seed,
        seat,
        arm,
        result.terminated,
        result.winner,
        tuple(replace(row, targets=t) for row, t in zip(rows, targets, strict=True)),
        tuple(audits),
    )
