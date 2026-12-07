"""Opening counterfactual runner mechanics on excluded synthetic seeds."""


def test_capture_reaches_exact_second_setup_menu_and_raw_root():
    from tools.second_settlement_counterfactual import capture_second_root

    root = capture_second_root(board_seed=7, focal_seat=3)
    assert root.view.context.kind == "BUILD_INITIAL_SETTLEMENT"
    assert root.view.player_id == 3
    assert sum(building.owner == 3 for building in root.view.buildings) == 1
    assert root.view.legal_actions[root.raw_index] is root.raw_action
    assert root.candidate_indices[0] == root.raw_index
    assert len(root.candidate_indices) == 5
    assert all(
        root.view.legal_actions[index].kind == "BUILD_SETTLEMENT"
        for index in root.candidate_indices
    )


def test_sampled_world_restores_public_root_and_copies_opponent_rng():
    import random

    from tools.second_settlement_counterfactual import capture_second_root, sample_root_world

    root = capture_second_root(board_seed=7, focal_seat=3)
    original_deck = tuple(root.game.game.state.development_listdeck)
    world = sample_root_world(root, slot=0, world_seed=1001, chance_seed=1002)
    assert world.game.observe() == root.view
    assert tuple(world.game.observe().legal_actions) == root.view.legal_actions
    assert sorted(world.game.game.state.development_listdeck) == sorted(original_deck)
    assert tuple(root.game.game.state.development_listdeck) == original_deck
    assert world.game._rng_state == random.Random(1002).getstate()
    for seat, policy in root.opponents.items():
        assert world.opponents[seat] is not policy
        assert world.opponents[seat].rng.getstate() == policy.rng.getstate()


def test_paired_candidate_order_cannot_change_complete_game_outcomes():
    from tools.second_settlement_counterfactual import (
        capture_second_root,
        run_candidate_world,
        sample_root_world,
    )

    root = capture_second_root(board_seed=7, focal_seat=3)
    world = sample_root_world(root, slot=0, world_seed=1001, chance_seed=1002)
    first, second = root.candidate_indices[:2]
    ordered = {index: run_candidate_world(root, world, index) for index in (first, second)}
    reversed_order = {index: run_candidate_world(root, world, index) for index in (second, first)}
    assert ordered == reversed_order
    assert all(outcome.resolved and outcome.steps > 1 for outcome in ordered.values())
    assert all(outcome.root_index in root.candidate_indices for outcome in ordered.values())


def test_continuation_reuses_step_observation_without_a_third_public_rebuild(monkeypatch):
    from colonist_rl.simulator import FourPlayerGame
    from tools.second_settlement_counterfactual import (
        capture_second_root,
        run_candidate_world,
        sample_root_world,
        seed_pair,
    )

    root = capture_second_root(board_seed=7, focal_seat=3)
    world_seed, chance_seed = seed_pair("TRAIN_FEASIBILITY", 7, 3, 0)
    world = sample_root_world(root, slot=0, world_seed=world_seed, chance_seed=chance_seed)
    candidate = root.candidate_indices[0]
    expected = run_candidate_world(root, world, candidate)
    original_observe = FourPlayerGame.observe
    observations = 0

    def count_real_observation(self, player_id=None):
        nonlocal observations
        observations += 1
        return original_observe(self, player_id)

    monkeypatch.setattr(FourPlayerGame, "observe", count_real_observation)
    outcome = run_candidate_world(root, world, candidate)
    assert outcome == expected and outcome.resolved
    # Each step already makes an internal legality observation and returns the
    # next one. A third read repeats expensive public belief reconciliation.
    assert observations <= 2 * outcome.steps + 1


def test_world_and_chance_seeds_are_domain_separated_and_frozen():
    from tools.second_settlement_counterfactual import seed_pair

    pair = seed_pair("TRAIN_FEASIBILITY", 157650000, 0, 0)
    assert pair == (
        57365320352015409612367685788492533892706665758136011185878527273272190241958,
        82712705597089857483258134988741916717616769124224521637150286821099434473963,
    )
    assert pair != seed_pair("TRAIN_FEASIBILITY", 157650000, 0, 1)
    assert pair != seed_pair("TRAIN_FIT", 157650000, 0, 0)


def test_sampled_deck_ignores_unseen_source_deck_order():
    import copy
    from dataclasses import replace

    from tools.second_settlement_counterfactual import capture_second_root, sample_root_world

    root = capture_second_root(board_seed=7, focal_seat=3)
    changed_game = copy.deepcopy(root.game)
    changed_game.game.state.development_listdeck.reverse()
    changed = replace(root, game=changed_game)
    assert changed.game.observe() == root.view
    one = sample_root_world(root, slot=0, world_seed=1001, chance_seed=1002)
    two = sample_root_world(changed, slot=0, world_seed=1001, chance_seed=1002)
    assert one.game.game.state.development_listdeck == two.game.game.state.development_listdeck
    assert one.game.observe() == two.game.observe() == root.view


def test_case_receipt_binds_public_view_candidates_and_private_seed_schedule():
    import copy
    import json

    import pytest

    from tools.second_settlement_counterfactual import (
        capture_second_root,
        freeze_case_receipt,
        verify_case_receipt,
    )

    root = capture_second_root(board_seed=7, focal_seat=3)
    receipt = freeze_case_receipt(root, role="TRAIN_FEASIBILITY", world_count=4)
    assert receipt["board_seed"] == 7
    assert receipt["focal_seat"] == 3
    assert receipt["candidate_indices"] == list(root.candidate_indices)
    assert len(receipt["seed_pairs_hex"]) == 4
    assert len(receipt["candidate_features"]) == 5
    assert receipt["public_prefix"][-1]["sequence"] == root.view.context.version
    assert "development_listdeck" not in json.dumps(receipt)
    verify_case_receipt(root, receipt)
    tampered = copy.deepcopy(receipt)
    tampered["candidate_indices"][0] = tampered["candidate_indices"][1]
    with pytest.raises(ValueError, match="receipt"):
        verify_case_receipt(root, tampered)


def test_case_journal_is_exclusive_and_sha_verified(tmp_path):
    import json

    import pytest

    from tools.second_settlement_counterfactual import (
        capture_second_root,
        freeze_case_receipt,
        read_verified_json,
        verify_case_receipt,
        write_exclusive_json,
    )

    root = capture_second_root(board_seed=7, focal_seat=3)
    receipt = freeze_case_receipt(root, role="TRAIN_FEASIBILITY", world_count=4)
    path = tmp_path / "case.json"
    digest = write_exclusive_json(path, receipt)
    loaded = read_verified_json(path, digest)
    assert loaded == json.loads(json.dumps(receipt))
    verify_case_receipt(root, loaded)
    with pytest.raises(FileExistsError):
        write_exclusive_json(path, receipt)
    path.write_text('{"tampered":true}')
    with pytest.raises(ValueError, match="SHA-256"):
        read_verified_json(path, digest)
