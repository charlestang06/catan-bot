from copy import deepcopy

import torch
from test_race_ssl import view

from colonist_rl.policy import GraphPolicy
from colonist_rl.race_ssl import DIRECT, ForecastRow, ForecastTargets
from colonist_rl.race_ssl_capture import Episode
from colonist_rl.race_ssl_model import (
    ForecastModel,
    fit_forecast,
    load_pretrained_backbone,
    save_pretrained_backbone,
)


def test_forecast_pretraining_transfers_only_backbone(tmp_path):
    torch.set_num_threads(1)
    source = GraphPolicy(hidden_size=8)
    initial = deepcopy(source.state_dict())
    model = ForecastModel(source)
    source_row = ForecastRow(view(), 0, None, ForecastTargets(DIRECT, None, True, False))
    episode = Episode(7, 0, "raw", True, 0, (source_row,))
    updates = fit_forecast(model, (episode,), epochs=1, batch_size=1)
    assert len(updates) == 1
    assert not torch.equal(initial["node_in.weight"], source.node_in.weight)
    assert torch.equal(initial["action_in.weight"], source.action_in.weight)

    path = tmp_path / "pretrained.pt"
    save_pretrained_backbone(source, path)
    destination = GraphPolicy(hidden_size=8)
    action_head = destination.action_in.weight.detach().clone()
    load_pretrained_backbone(destination, path)
    assert torch.equal(destination.node_in.weight, source.node_in.weight)
    assert torch.equal(destination.gru.weight_hh, source.gru.weight_hh)
    assert torch.equal(destination.action_in.weight, action_head)
