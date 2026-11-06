"""Pure diagnostic ranking from the archived, retired opening surrogate."""


def test_retired_source_bytes_and_public_ranking_match_old_policy():
    import hashlib
    from pathlib import Path

    from colonist_rl import _retired_opening_draft_de857d3 as archived
    from tools.retired_opening_surrogate_rank import rank_same_menu, score_same_menu
    from tools.second_settlement_counterfactual import capture_second_root

    assert hashlib.sha256(Path(archived.__file__).read_bytes()).hexdigest() == (
        "585ddde614c532d42d27c545f518326ddcc2f0188ed91550a0f9446bee06c06b"
    )
    root = capture_second_root(7, 3)
    all_indices = tuple(range(len(root.view.legal_actions)))
    scores = score_same_menu(root.view, all_indices)
    assert len(scores) == len(all_indices)
    best = rank_same_menu(root.view, all_indices)
    assert best in all_indices
    old = archived.OpeningDraftPolicy(seed=11)
    old_plan = old.plan(root.view)
    raw_score = scores[root.raw_index]
    if scores[best] >= raw_score + 0.25:
        assert old_plan.root_index == best
    else:
        assert old_plan.root_index == root.raw_index


def test_retired_ranking_uses_only_public_observation():
    import copy
    import random
    from dataclasses import replace

    from tools.retired_opening_surrogate_rank import rank_same_menu, score_same_menu
    from tools.second_settlement_counterfactual import capture_second_root

    root = capture_second_root(7, 3)
    changed_game = copy.deepcopy(root.game)
    changed_game.game.state.development_listdeck.reverse()
    changed_game._rng_state = random.Random(999).getstate()
    changed = replace(root, game=changed_game)
    assert changed.game.observe() == root.view
    assert score_same_menu(changed.view, changed.candidate_indices) == score_same_menu(
        root.view, root.candidate_indices
    )
    assert rank_same_menu(changed.view, changed.candidate_indices) == rank_same_menu(
        root.view, root.candidate_indices
    )


def test_retired_ranking_replays_saved_public_case_without_engine_state():
    import json

    from tools.retired_opening_surrogate_rank import rank_receipt_same_menu, rank_same_menu
    from tools.second_settlement_counterfactual import capture_second_root, freeze_case_receipt

    root = capture_second_root(8, 0)
    receipt = freeze_case_receipt(root, role="TRAIN_FEASIBILITY", world_count=4)
    detached = json.loads(json.dumps(receipt))
    assert rank_receipt_same_menu(detached) == rank_same_menu(root.view, root.candidate_indices)
