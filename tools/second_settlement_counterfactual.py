"""Private simulator sampler for public second-settlement outcome labels.

Engine state and opponent RNGs remain inside this research tool. The policy and
feature encoder receive only ``Observation`` plus original current legal roots.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from colonist_rl.contracts import DEVELOPMENT_CARDS, Action, Observation
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.second_settlement_outcome import candidate_indices, public_features
from colonist_rl.simulator import FourPlayerGame


@dataclass(frozen=True)
class OpeningRoot:
    board_seed: int
    focal_seat: int
    view: Observation
    game: FourPlayerGame
    opponents: dict[int, HeuristicPolicy]
    raw_index: int
    raw_action: Action
    candidate_indices: tuple[int, ...]


def capture_second_root(board_seed: int, focal_seat: int) -> OpeningRoot:
    """Stop an unchanged raw-vs-3H setup at the focal second settlement."""
    if type(board_seed) is not int or board_seed < 0:
        raise ValueError("logical board seed must be a nonnegative integer")
    if type(focal_seat) is not int or focal_seat not in range(4):
        raise ValueError("focal seat must be in 0..3")
    game = FourPlayerGame(max_steps=20_000)
    game.reset(seed=board_seed)
    opponents = {
        seat: HeuristicPolicy(board_seed + seat) for seat in range(4) if seat != focal_seat
    }
    raw = PublicTurnPlannerPolicy()
    for _ in range(16):
        view = game.observe()
        if (
            view.context.kind == "BUILD_INITIAL_SETTLEMENT"
            and view.player_id == focal_seat
            and sum(building.owner == focal_seat for building in view.buildings) == 1
        ):
            plan = raw.plan(view)
            if plan.first_action is not view.legal_actions[plan.root_index]:
                raise ValueError("raw root lost exact legal-menu identity")
            indices = candidate_indices(view, plan.root_index)
            return OpeningRoot(
                board_seed,
                focal_seat,
                view,
                game,
                opponents,
                plan.root_index,
                plan.first_action,
                indices,
            )
        actor = view.player_id
        action = raw.act(view) if actor == focal_seat else opponents[actor].act(view)
        if not any(action is current for current in view.legal_actions):
            raise ValueError("setup policy returned an action outside the current legal menu")
        result = game.step(action)
        if result.terminated or result.truncated:
            raise ValueError("game ended before the focal second settlement")
    raise ValueError("focal second settlement was not reached within the setup cap")


@dataclass(frozen=True)
class OpeningWorld:
    slot: int
    world_seed: int
    chance_seed: int
    root_view: Observation
    game: FourPlayerGame
    opponents: dict[int, HeuristicPolicy]


def sample_root_world(
    root: OpeningRoot, *, slot: int, world_seed: int, chance_seed: int
) -> OpeningWorld:
    """Reshuffle only hidden chance from one captured public setup root."""
    import copy
    import random

    if (
        type(slot) is not int
        or slot not in range(8)
        or type(world_seed) is not int
        or world_seed < 0
        or type(chance_seed) is not int
        or chance_seed < 0
        or world_seed == chance_seed
    ):
        raise ValueError("invalid independent opening world/chance seed pair")
    game = copy.deepcopy(root.game)
    opponents = copy.deepcopy(root.opponents)
    if any(player.development_count for player in root.view.players) or any(root.view.development):
        raise ValueError("second-settlement root unexpectedly holds development cards")
    deck = [
        card
        for card, count in zip(DEVELOPMENT_CARDS, root.view.rules.development_cards, strict=True)
        for _ in range(count)
    ]
    if sorted(game.game.state.development_listdeck) != sorted(deck):
        raise ValueError("source setup deck inventory disagrees with the public rules")
    random.Random(world_seed).shuffle(deck)
    game.game.state.development_listdeck = deck
    game._rng_state = random.Random(chance_seed).getstate()
    if game.observe() != root.view:
        raise ValueError("sampled opening world changed the exact public root or menu")
    return OpeningWorld(slot, world_seed, chance_seed, root.view, game, opponents)


@dataclass(frozen=True)
class OpeningOutcome:
    world_slot: int
    root_index: int
    won: bool
    focal_final_vp: int
    strongest_opponent_final_vp: int
    winner: int
    steps: int
    resolved: bool


def run_candidate_world(
    root: OpeningRoot,
    world: OpeningWorld,
    root_index: int,
    *,
    deadline: float | None = None,
) -> OpeningOutcome:
    """Clone matched world/opponent RNGs, execute one exact root, finish raw-vs-3H."""
    import copy
    import math
    import time

    if type(root_index) is not int or root_index not in root.candidate_indices:
        raise ValueError("root index must name a frozen exact candidate")
    if world.root_view is not root.view:
        raise ValueError("sampled world is not bound to the captured root")
    if deadline is not None and (not math.isfinite(deadline) or time.monotonic() >= deadline):
        raise TimeoutError("opening continuation deadline expired before the root")
    game = copy.deepcopy(world.game)
    opponents = copy.deepcopy(world.opponents)
    if game.observe() != root.view:
        raise ValueError("paired clone lost exact public root or ordered legal menu")
    action = root.view.legal_actions[root_index]
    result = game.step(action)
    steps = 1
    raw = PublicTurnPlannerPolicy()
    while not (result.terminated or result.truncated):
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError("opening continuation deadline expired")
        view = result.observation
        selected = (
            raw.act(view)
            if view.player_id == root.focal_seat
            else opponents[view.player_id].act(view)
        )
        if not any(selected is legal for legal in view.legal_actions):
            raise ValueError("continuation policy returned an action outside its own legal menu")
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError("opening continuation deadline expired after policy selection")
        result = game.step(selected)
        steps += 1
    if result.truncated or not result.terminated or result.winner is None:
        raise ValueError("opening continuation did not resolve under the total-step cap")
    points = game._actual_vp()
    return OpeningOutcome(
        world.slot,
        root_index,
        result.winner == root.focal_seat,
        points[root.focal_seat],
        max(points[seat] for seat in range(4) if seat != root.focal_seat),
        result.winner,
        steps,
        True,
    )


def seed_pair(role: str, board_seed: int, focal_seat: int, slot: int) -> tuple[int, int]:
    """Derive independent full-width world/chance seeds from a fixed study key."""
    import hashlib

    if role not in ("TRAIN_FEASIBILITY", "TRAIN_FIT", "LABEL_VALIDATION"):
        raise ValueError("unknown second-settlement data role")
    if (
        type(board_seed) is not int
        or board_seed < 0
        or type(focal_seat) is not int
        or focal_seat not in range(4)
        or type(slot) is not int
        or slot not in range(8)
    ):
        raise ValueError("invalid second-settlement case/slot identity")

    def derive(domain: str) -> int:
        payload = (
            f"second-settlement-outcome/1|20261106|{role}|{board_seed}|{focal_seat}|{slot}|{domain}"
        )
        return int.from_bytes(hashlib.sha256(payload.encode("ascii")).digest(), "big")

    return derive("world"), derive("chance")


def _digest(value) -> str:
    import hashlib
    import json

    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def freeze_case_receipt(root: OpeningRoot, *, role: str, world_count: int) -> dict:
    """Detach a complete public root and pre-outcome seed/candidate schedule."""
    if type(world_count) is not int or world_count not in (4, 8):
        raise ValueError("opening study requires four or eight matched worlds")
    if root.view.legal_actions[root.raw_index] is not root.raw_action:
        raise ValueError("raw opening root lost current-menu identity")
    prefix = [asdict(event) for event in root.game._events[root.focal_seat]]
    if root.view.events != tuple(root.game._events[root.focal_seat][-64:]):
        raise ValueError("complete focal public prefix does not match root event tail")
    if not prefix or prefix[-1]["sequence"] != root.view.context.version:
        raise ValueError("focal public prefix does not end at the root version")
    before = asdict(root.view)
    menu = [asdict(action) for action in root.view.legal_actions]
    candidate_features = [
        list(public_features(root.view, root.view.legal_actions[index]))
        for index in root.candidate_indices
    ]
    seed_pairs = [
        [f"{seed:064x}" for seed in seed_pair(role, root.board_seed, root.focal_seat, slot)]
        for slot in range(world_count)
    ]
    return {
        "format": "second-settlement-case/1",
        "role": role,
        "board_seed": root.board_seed,
        "focal_seat": root.focal_seat,
        "version": root.view.context.version,
        "public_observation": before,
        "public_observation_sha256": _digest(before),
        "ordered_menu_sha256": _digest(menu),
        "public_prefix": prefix,
        "public_prefix_sha256": _digest(prefix),
        "raw_index": root.raw_index,
        "candidate_indices": list(root.candidate_indices),
        "candidate_features": candidate_features,
        "candidate_features_sha256": _digest(candidate_features),
        "seed_pairs_hex": seed_pairs,
    }


def verify_case_receipt(root: OpeningRoot, receipt: dict) -> None:
    """Reject any changed public packet, candidate, or frozen seed binding."""
    if type(receipt) is not dict or receipt.get("format") != "second-settlement-case/1":
        raise ValueError("invalid second-settlement case receipt")
    seeds = receipt.get("seed_pairs_hex")
    if type(seeds) is not list:
        raise ValueError("invalid second-settlement case receipt seeds")
    expected = freeze_case_receipt(root, role=receipt.get("role"), world_count=len(seeds))
    if _digest(receipt) != _digest(expected):
        raise ValueError("second-settlement case receipt differs from current public root")


def write_exclusive_json(path, value) -> str:
    """Persist one canonical journal once; an interrupted file is never replaced."""
    import hashlib
    import json
    import os
    from pathlib import Path

    payload = (
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()
    with Path(path).open("xb") as output:
        output.write(payload)
        output.flush()
        os.fsync(output.fileno())
    return hashlib.sha256(payload).hexdigest()


def read_verified_json(path, expected_sha256: str):
    """Read a frozen journal only when its exact bytes match the manifest."""
    import hashlib
    import json
    import re
    from pathlib import Path

    if re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is None:
        raise ValueError("journal SHA-256 must be a lowercase digest")
    source = Path(path).read_bytes()
    if hashlib.sha256(source).hexdigest() != expected_sha256:
        raise ValueError("journal SHA-256 mismatch")

    def unique_pairs(pairs):
        body = {}
        for key, value in pairs:
            if key in body:
                raise ValueError("duplicate journal key")
            body[key] = value
        return body

    try:
        return json.loads(source, object_pairs_hook=unique_pairs)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("journal is not valid JSON") from exc
