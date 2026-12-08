"""Use a trained settlement policy for a v8 player's two starting placements."""

from __future__ import annotations

import torch

from ..settlement_graph import load_opening_policy
from .opening_position_value import setup_stage
from .policy import PlannerPolicy


class SettlementOpeningPlanner(PlannerPolicy):
    def __init__(self, opening_model, **v8_options):
        super().__init__(**v8_options)
        self.opening_model = opening_model
        self.identity += "+learned-settlements"

    @classmethod
    def from_checkpoint(cls, path, *, expected_weights_sha256, **v8_options):
        model = load_opening_policy(path, expected_weights_sha256=expected_weights_sha256)
        return cls(model, **v8_options)

    @torch.no_grad()
    def choose_settlement(self, view):
        index = int(self.opening_model(view).logits.argmax())
        return view.legal_actions[index]

    def act(self, view):
        # Match training and evaluation: let v8 observe every root so its
        # continuation keeps the same per-game planner state.
        ordinary = super().act(view)
        if setup_stage(view) is not None:
            return self.choose_settlement(view)
        return ordinary
