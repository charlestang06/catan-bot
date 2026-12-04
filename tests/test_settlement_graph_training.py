from dataclasses import replace

import numpy as np
import pytest
import torch

from colonist_rl.contracts import RESOURCES
from colonist_rl.settlement_graph import (
    MODEL_TYPE,
    SettlementGraphPolicy,
    load_opening_policy,
    opening_menu,
    weight_digest,
)
from tools.seat_graph_opening_train import Batches, losses
from tools.seat_graph_study import draft


@pytest.fixture(scope="module")
def picks():
    decisions = draft(426149999, 0, 20261203)[3]
    return [row for row in decisions if row.view.player_id == 0]


def test_public_production_target_counts_both_sites(picks):
    for row in picks:
        view = row.view
        menu = opening_menu(view)
        assert len(menu.metrics) == len(view.legal_actions)
        for i, action in enumerate(view.legal_actions):
            sites = [b.vertex for b in view.buildings if b.owner == view.player_id] + [
                action.target
            ]
            expected = [0] * len(RESOURCES)
            for site in sites:
                for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True):
                    if tile.number and site in vertices:
                        expected[RESOURCES.index(tile.resource)] += 6 - abs(7 - tile.number)
            np.testing.assert_array_equal(menu.pips[i], expected)


def test_inference_uses_full_legal_order_without_teacher(picks):
    torch.manual_seed(407)
    net = SettlementGraphPolicy(8)
    view = picks[0].view
    first = net(view)
    permuted = net(replace(view, legal_actions=tuple(reversed(view.legal_actions))))
    torch.testing.assert_close(first.logits, permuted.logits.flip(0))
    torch.testing.assert_close(first.production_pips, permuted.production_pips.flip(0))
    assert first.memory is None
    assert net.act(view) == (view.legal_actions[int(first.logits.argmax())], None)


def test_policy_imitation_and_dense_ssl_gradients_exclude_padding(picks):
    data = Batches.build([(opening_menu(d.view), d.index) for d in picks])
    net = SettlementGraphPolicy(8)
    imitation, ssl, logits, _ = losses(net, data, torch.arange(2))
    assert torch.isneginf(logits[~data.mask]).all()
    gradient = torch.autograd.grad(imitation, logits, retain_graph=True)[0]
    assert (gradient[torch.arange(2), data.teacher] < 0).all()
    assert not gradient[~data.mask].any()
    (imitation + ssl).backward()
    assert net.actor[-1].weight.grad.abs().sum() > 0
    assert net.production.weight.grad.abs().sum() > 0


def test_frozen_weight_check_and_prediction_round_trip(tmp_path, picks):
    model = SettlementGraphPolicy(12)
    path = tmp_path / "opening.pt"
    torch.save({"model_type": MODEL_TYPE, "width": 12, "model_state": model.state_dict()}, path)
    loaded = load_opening_policy(path, expected_weights_sha256=weight_digest(model))
    torch.testing.assert_close(loaded(picks[1].view).logits, model(picks[1].view).logits)
    with pytest.raises(ValueError, match="frozen training report"):
        load_opening_policy(path, expected_weights_sha256="wrong")
