"""One public marginal point-affordance feature for legal bank trades."""

from __future__ import annotations

import torch

from .consequences import PUBLIC_BUILD_COSTS
from .contracts import Action, Observation
from .settlement_sites import connected_settlement_site_count

POINT_AFFORDANCE_SCHEMA = "public-point-affordance-v1"


def point_affordance_features(view: Observation, *, device="cpu") -> torch.Tensor:
    """Encode the legal menu with one public site check for all bank candidates."""
    values = torch.zeros((len(view.legal_actions), 1), device=device)
    context = view.context
    normal_build = (
        context.kind in ("TURN", "PLAY_TURN")
        and context.has_rolled
        and context.actor == context.turn_owner == view.player_id
    )
    if not normal_build:
        return values
    exchanges = []
    for index, action in enumerate(view.legal_actions):
        if action.kind != "MARITIME_TRADE":
            continue
        after_hand = tuple(
            have - give + receive
            for have, give, receive in zip(view.hand, action.give, action.receive)
        )
        if any(have < 0 for have in after_hand):
            raise ValueError("a legal exchange cannot spend more than the observed hand")
        exchanges.append((index, after_hand))
    if not exchanges:
        return values
    own = next(player for player in view.players if player.player_id == view.player_id)
    recipes = []
    if own.settlements_left > 0 and connected_settlement_site_count(view):
        recipes.append(PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"])
    if own.cities_left > 0 and any(
        building.owner == view.player_id and building.level == 1 for building in view.buildings
    ):
        recipes.append(PUBLIC_BUILD_COSTS["BUILD_CITY"])
    if not recipes:
        return values

    def gap(hand):
        return min(
            sum(max(0, cost - have) for cost, have in zip(recipe, hand)) for recipe in recipes
        )

    before = gap(view.hand)
    if before:
        for index, after_hand in exchanges:
            values[index, 0] = max(0, before - gap(after_hand)) / before
    return values


def point_affordance_feature(view: Observation, action: Action, *, device="cpu") -> torch.Tensor:
    """Fraction of the nearest point-recipe card gap removed by one legal bank trade."""
    index = next((i for i, original in enumerate(view.legal_actions) if action is original), None)
    if index is None:
        raise ValueError("point affordance requires a present legal action")
    if action.kind != "MARITIME_TRADE":
        return torch.zeros(1, device=device)
    return point_affordance_features(view, device=device)[index]
