"""A public-only opening review must reject drift before drawing a board."""

from __future__ import annotations

import copy

import pytest


def test_blind_render_marks_exact_raw_and_selected_candidate():
    from tools.render_opening_case import render_case
    from tools.second_settlement_counterfactual import capture_second_root, freeze_case_receipt

    root = capture_second_root(7, 3)
    receipt = freeze_case_receipt(root, role="TRAIN_FEASIBILITY", world_count=4)
    selected = root.candidate_indices[1]
    page = render_case(receipt, chosen_index=selected)

    assert "Blind public opening review" in page
    assert "rollout outcome" not in page.lower()
    assert page.count('class="candidate-marker') == len(root.candidate_indices)
    assert f'data-action-index="{root.raw_index}"' in page
    assert f'data-action-index="{selected}"' in page
    assert "Raw" in page and "Chosen" in page


def test_blind_render_rejects_tampered_public_packet_and_unlisted_choice():
    from tools.render_opening_case import render_case
    from tools.second_settlement_counterfactual import capture_second_root, freeze_case_receipt

    root = capture_second_root(7, 3)
    receipt = freeze_case_receipt(root, role="TRAIN_FEASIBILITY", world_count=4)
    tampered = copy.deepcopy(receipt)
    tampered["public_observation"]["board"]["tiles"][0]["number"] = 12
    with pytest.raises(ValueError, match="digest|public"):
        render_case(tampered)
    unlisted = next(
        i for i in range(len(root.view.legal_actions)) if i not in root.candidate_indices
    )
    with pytest.raises(ValueError, match="candidate"):
        render_case(receipt, chosen_index=unlisted)
