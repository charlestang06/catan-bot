"""Public-only same-menu ranking from the exact retired affordability surrogate.

The archived module is byte-identical to evaluated commit de857d3. This
adapter reads a current Observation and original legal candidate indices only.
It never selects from a different pool or asks the archived policy for its one
chosen action in place of scoring every frozen candidate.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from colonist_rl import _retired_opening_draft_de857d3 as archived
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.board import RulesConfig
from colonist_rl.contracts import Observation

ARCHIVED_FILE_SHA256 = "585ddde614c532d42d27c545f518326ddcc2f0188ed91550a0f9446bee06c06b"
ARCHIVED_COMMIT = "de857d3c9a4804df37b7341d79df91e4b6b0582d"


def score_same_menu(view: Observation, candidate_indices: tuple[int, ...]) -> tuple[float, ...]:
    """Return the retired projected-pair score for every exact candidate root."""
    if hashlib.sha256(Path(archived.__file__).read_bytes()).hexdigest() != ARCHIVED_FILE_SHA256:
        raise ValueError("retired surrogate source bytes differ from evaluated commit")
    if (
        not isinstance(view, Observation)
        or view.rules != RulesConfig.standard()
        or len(view.players) != 4
        or view.context.kind != "BUILD_INITIAL_SETTLEMENT"
        or view.context.actor != view.player_id
        or len(view.buildings) not in range(4, 8)
        or sum(building.owner == view.player_id for building in view.buildings) != 1
        or any(building.level != 1 for building in view.buildings)
        or archived._ORDER[len(view.buildings)] != view.player_id
        or not candidate_indices
        or len(set(candidate_indices)) != len(candidate_indices)
        or any(
            type(index) is not int or index not in range(len(view.legal_actions))
            for index in candidate_indices
        )
    ):
        raise ValueError("same-menu retired ranking requires a legal own second settlement")
    if any(view.legal_actions[index].kind != "BUILD_SETTLEMENT" for index in candidate_indices):
        raise ValueError("same-menu retired ranking requires settlement actions")
    forecast = archived._BoardForecast(view.board, seed=11)
    placements = [(building.vertex, building.owner) for building in view.buildings]
    occupied = tuple(vertex for vertex, _ in placements)
    if {action.target for action in view.legal_actions} != set(
        archived.legal_setup_sites(view.board, occupied)
    ):
        raise ValueError("current legal settlement menu differs from archived public geometry")
    values = []
    for index in candidate_indices:
        action = view.legal_actions[index]
        value, _ = archived._finish_with_best_second(
            forecast,
            [*placements, (action.target, view.player_id)],
            len(placements) + 1,
            view.player_id,
        )
        values.append(float(value))
    return tuple(values)


def rank_same_menu(view: Observation, candidate_indices: tuple[int, ...]) -> int:
    """Return the original legal-menu index with highest retired score."""
    scores = score_same_menu(view, candidate_indices)
    position = max(
        range(len(candidate_indices)),
        key=lambda at: (
            scores[at],
            -view.legal_actions[candidate_indices[at]].target,
        ),
    )
    return candidate_indices[position]


def rank_receipt_same_menu(receipt: dict) -> int:
    """Decode one detached public root and rank only its saved candidate indices."""
    if type(receipt) is not dict or receipt.get("format") != "second-settlement-case/1":
        raise ValueError("invalid public opening case receipt")
    body = receipt.get("public_observation")
    payload = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if hashlib.sha256(payload.encode("utf-8")).hexdigest() != receipt.get(
        "public_observation_sha256"
    ):
        raise ValueError("public opening observation digest differs from receipt")
    indices = receipt.get("candidate_indices")
    if type(indices) is not list:
        raise ValueError("public opening receipt has no candidate indices")
    view = view_from_dict({"format": "colonist-rl.observation", "version": 1, "observation": body})
    return rank_same_menu(view, tuple(indices))
