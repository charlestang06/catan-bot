"""Public-only second-settlement decision mechanics on a small literal board."""

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import Action, Building, DecisionContext, Observation, PublicPlayer


def _view() -> Observation:
    board = BoardSpec.from_hexes(
        ((0, 0), (1, 0), (0, 1)),
        ("ORE", "WHEAT", "BRICK"),
        (6, 8, 5),
    )
    # Hex geometry makes vertex 2 touch all three productive tiles; vertex 4
    # touches only ore and vertex 8 only wheat. These are original legal roots.
    return Observation(
        player_id=0,
        board=board,
        rules=RulesConfig.standard(),
        context=DecisionContext("BUILD_INITIAL_SETTLEMENT", 0, 0, 8),
        players=tuple(PublicPlayer(i, 1, 0, 0) for i in range(4)),
        hand=(0, 0, 0, 0, 0),
        development=(0, 0, 0, 0, 0),
        buildings=(Building(0, 0), Building(6, 1), Building(10, 2), Building(12, 3)),
        roads=(),
        robber_tile=0,
        legal_actions=(
            Action("BUILD_SETTLEMENT", target=4),
            Action("BUILD_SETTLEMENT", target=2),
            Action("BUILD_SETTLEMENT", target=8),
        ),
    )


def test_public_features_count_tile_pips_and_second_pick_resources():
    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS, public_features

    view = _view()
    values = dict(zip(FEATURE_COLUMNS, public_features(view, view.legal_actions[1]), strict=True))
    assert values["candidate_pips_BRICK"] == 4.0
    assert values["candidate_pips_WHEAT"] == 5.0
    assert values["candidate_pips_ORE"] == 5.0
    assert values["combined_pips_ORE"] == 10.0
    assert values["starting_BRICK"] == 1.0
    assert values["starting_WHEAT"] == 1.0
    assert values["starting_ORE"] == 1.0
    assert values["board_pips_ORE"] == 5.0
    assert values["opponent_pips_BRICK"] == 8.0
    assert values["port_ratio_ORE"] == 4.0


def test_candidate_set_keeps_raw_root_then_publicly_diverse_legal_sites():
    from colonist_rl.second_settlement_outcome import candidate_indices

    view = _view()
    # The raw production leader at index 1 covers all three tiles. A fixed
    # farthest-first rule covers the wheat-only and ore-only alternatives next.
    assert candidate_indices(view, raw_index=1) == (1, 2, 0)


def test_public_opponent_position_changes_relative_candidate_value_features():
    from dataclasses import replace

    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS, public_features

    view = _view()
    action = view.legal_actions[1]
    original = dict(zip(FEATURE_COLUMNS, public_features(view, action), strict=True))
    changed = replace(
        view,
        buildings=(Building(0, 0), Building(6, 1), Building(10, 2), Building(4, 3)),
    )
    shifted = dict(zip(FEATURE_COLUMNS, public_features(changed, action), strict=True))
    assert original["candidate_pips_ORE"] == shifted["candidate_pips_ORE"] == 5.0
    assert original["relative_opp_share_ORE"] == 10.0
    assert shifted["relative_opp_share_ORE"] == 10.0 / 6.0
    assert original["scarcity_pips_ORE"] == shifted["scarcity_pips_ORE"] == 5.0 / 6.0


def test_port_match_reflects_candidate_specific_conversion_option():
    from dataclasses import replace

    from colonist_rl.board import Port
    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS, public_features

    view = _view()
    board_with_port = replace(view.board, ports=(Port((2, 9), "ORE", 2),))
    with_port = replace(view, board=board_with_port)
    values = dict(
        zip(FEATURE_COLUMNS, public_features(with_port, with_port.legal_actions[1]), strict=True)
    )
    assert values["port_ratio_ORE"] == 2.0
    assert values["port_match_ORE"] == 20.0
    assert values["port_match_WHEAT"] == 0.0


def test_public_features_include_contested_sites_and_pair_complementarity():
    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS, public_features

    view = _view()
    values = dict(zip(FEATURE_COLUMNS, public_features(view, view.legal_actions[1]), strict=True))
    # After choosing vertex 2, the best unblocked vertex is wheat-only vertex 8.
    assert values["remaining_best_h_score"] == 8.4
    assert values["own_expansion_best_h_score"] == 8.4
    assert values["candidate_h_score"] == 21.65
    assert values["city_pair_balance"] == 2.5


def test_value_wrapper_overrides_only_second_settlement_with_original_action():
    from dataclasses import replace

    from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
    from colonist_rl.second_settlement_outcome import (
        FEATURE_COLUMNS,
        FrozenSecondSettlementValue,
        SecondSettlementOutcomePolicy,
    )

    coefficients = [0.0] * len(FEATURE_COLUMNS)
    coefficients[FEATURE_COLUMNS.index("candidate_pips_WHEAT")] = -0.1
    model = FrozenSecondSettlementValue(
        mean=tuple(0.0 for _ in FEATURE_COLUMNS),
        scale=tuple(1.0 for _ in FEATURE_COLUMNS),
        win_coef=tuple(coefficients),
        margin_coef=tuple(0.0 for _ in FEATURE_COLUMNS),
    )
    parent = PublicTurnPlannerPolicy()
    policy = SecondSettlementOutcomePolicy(model, parent=parent)
    view = _view()
    assert parent.plan(view).first_action is view.legal_actions[1]
    chosen = policy.plan(view)
    assert chosen.first_action is view.legal_actions[0]
    assert chosen.root_index == 0
    assert policy.act(view) is view.legal_actions[0]

    road = Action("BUILD_ROAD", target=0)
    other_phase = replace(
        view,
        context=replace(view.context, kind="BUILD_INITIAL_ROAD"),
        legal_actions=(road,),
    )
    assert policy.plan(other_phase).first_action is parent.plan(other_phase).first_action


def test_public_features_expose_seat_dependent_candidate_interaction():
    from dataclasses import replace

    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS, public_features

    view = _view()
    seat_one = replace(
        view,
        player_id=1,
        context=replace(view.context, actor=1, turn_owner=1),
        buildings=(Building(0, 1), Building(6, 0), Building(10, 2), Building(12, 3)),
    )
    zero = dict(zip(FEATURE_COLUMNS, public_features(view, view.legal_actions[1]), strict=True))
    one = dict(
        zip(FEATURE_COLUMNS, public_features(seat_one, seat_one.legal_actions[1]), strict=True)
    )
    assert zero["seat_candidate_pips_ORE"] == 0.0
    assert one["seat_candidate_pips_ORE"] == 5.0 / 3.0
    assert zero["pick_slot"] == one["pick_slot"] == 4.0


def test_frozen_model_loader_binds_exact_bytes_and_public_columns(tmp_path):
    import hashlib
    import json

    import pytest

    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS, load_frozen_model

    bundle = {
        "schema": "second-settlement-outcome-linear/1",
        "columns": list(FEATURE_COLUMNS),
        "mean": [0.0] * len(FEATURE_COLUMNS),
        "scale": [1.0] * len(FEATURE_COLUMNS),
        "win_coef": [0.0] * len(FEATURE_COLUMNS),
        "margin_coef": [0.0] * len(FEATURE_COLUMNS),
        "train_data_sha256": "a" * 64,
        "fit_seed": 11,
        "regularization": 10.0,
    }
    path = tmp_path / "opening-value.json"
    body = json.dumps(bundle, sort_keys=True).encode()
    path.write_bytes(body)
    digest = hashlib.sha256(body).hexdigest()
    assert load_frozen_model(path, expected_sha256=digest).score((0.0,) * len(FEATURE_COLUMNS)) == (
        0.0,
        0.0,
    )
    with pytest.raises(ValueError, match="SHA-256"):
        load_frozen_model(path, expected_sha256="b" * 64)
    bundle["columns"][0], bundle["columns"][1] = bundle["columns"][1], bundle["columns"][0]
    body = json.dumps(bundle, sort_keys=True).encode()
    path.write_bytes(body)
    with pytest.raises(ValueError, match="columns"):
        load_frozen_model(path, expected_sha256=hashlib.sha256(body).hexdigest())


def test_hidden_deck_and_chance_perturbation_cannot_change_public_second_pick():
    import copy
    import random

    from colonist_rl.opponents import HeuristicPolicy
    from colonist_rl.second_settlement_outcome import (
        FEATURE_COLUMNS,
        FrozenSecondSettlementValue,
        SecondSettlementOutcomePolicy,
        public_features,
    )
    from colonist_rl.simulator import FourPlayerGame

    game = FourPlayerGame(max_steps=100)
    view = game.reset(seed=7)  # Synthetic mechanics fixture, outside every study role.
    h = HeuristicPolicy(33)
    for _ in range(16):
        if (
            view.context.kind == "BUILD_INITIAL_SETTLEMENT"
            and sum(b.owner == view.player_id for b in view.buildings) == 1
        ):
            break
        view = game.step(h.act(view)).observation
    else:
        raise AssertionError("synthetic setup did not reach a second settlement")
    original = copy.deepcopy(game)
    perturbed = copy.deepcopy(game)
    perturbed.game.state.development_listdeck.reverse()
    perturbed._rng_state = random.Random(123456789).getstate()
    assert original.game.state.development_listdeck != perturbed.game.state.development_listdeck
    first = original.observe()
    second = perturbed.observe()
    assert first == second
    assert first.legal_actions == second.legal_actions
    assert [public_features(first, action) for action in first.legal_actions] == [
        public_features(second, action) for action in second.legal_actions
    ]
    model = FrozenSecondSettlementValue(
        mean=(0.0,) * len(FEATURE_COLUMNS),
        scale=(1.0,) * len(FEATURE_COLUMNS),
        win_coef=(0.0,) * len(FEATURE_COLUMNS),
        margin_coef=(0.0,) * len(FEATURE_COLUMNS),
    )
    policy = SecondSettlementOutcomePolicy(model)
    assert policy.act(first) == policy.act(second)
