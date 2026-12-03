"""Estimate a proposed fallback offer's effect on two players' terminal wins."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.incoming_trade_risk import hand_after_trade, point_build_options, possible_trade_hands
from colonist_rl.settlement_sites import settlement_exclusion, settlement_site_distances


FEATURES = (
    "focal_public_points_fraction",
    "recipient_lead_over_other_players",
    "focal_newly_funds_development_recipe",
    "focal_new_road_site_readiness",
    "focal_point_recipe_progress_change",
    "recipient_can_pay_sample_share",
    "recipient_immediate_build_points_change",
    "recipient_development_recipe_change",
    "recipient_point_recipe_progress_change",
)
DEV = np.array(PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"])
ROAD = np.array(PUBLIC_BUILD_COSTS["BUILD_ROAD"])
SETTLE = np.array(PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"])


def _point_progress(hands, options):
    """Highest filled fraction of any publicly available point recipe."""
    ready = np.zeros(len(hands))
    for cost, _ in options:
        part = np.minimum(hands, cost).sum(axis=1) / sum(cost)
        ready = np.maximum(ready, part)
    return ready


def _build_points(hands, options):
    points = np.zeros(len(hands))
    for cost, value in options:
        points = np.maximum(points, (hands >= cost).all(axis=1) * value)
    return points


def features(view, offer):
    """Public pre-proposal view and the proposed price, with recipient hands sampled from public bounds."""
    actor = view.player_id
    if actor != offer.proposer or actor == offer.recipient:
        raise ValueError("pass pricing requires the proposer's own view")
    people = {p.player_id: p for p in view.players}
    after = np.asarray(hand_after_trade(view.hand, offer.give, offer.receive))
    if (after < 0).any():
        raise ValueError("unfunded price")
    before = np.asarray(view.hand)
    own = np.array([before, after])
    own_options = point_build_options(view, actor)
    own_progress = _point_progress(own, own_options)
    road_site = 0.0
    if (after >= ROAD).all() and not (before >= ROAD).all() and people[actor].roads_left:
        excluded = settlement_exclusion(view.board, view.buildings)
        distances = settlement_site_distances(view, actor, excluded)
        next_sites = {vertex for vertex, distance in distances.items() if distance == 1}
        if next_sites:
            pips = {vertex: 0 for vertex in next_sites}
            for tile in view.board.tiles:
                if tile.number and tile.id != view.robber_tile:
                    for vertex in view.board.tile_vertices[tile.id]:
                        if vertex in next_sites:
                            pips[vertex] += 6 - abs(7 - tile.number)
            retained = np.minimum(after - ROAD, SETTLE).sum() / SETTLE.sum()
            road_site = float(max(pips.values()) / 15 * retained)

    other = offer.recipient
    hands = np.asarray(possible_trade_hands(view, other), dtype=int).reshape(-1, 5)
    # Unconditioned hand samples retain the chance of being unable to supply
    # the requested resource. Conditional effects summarize only possible payers.
    can_pay = np.all(hands >= offer.receive, axis=1)
    pay_share = float(can_pay.mean()) if len(hands) else 0.0
    point_change = dev_change = progress_change = 0.0
    if can_pay.any():
        pre = hands[can_pay]
        post = pre - offer.receive + offer.give
        options = point_build_options(view, other)
        point_change = float((_build_points(post, options) - _build_points(pre, options)).mean())
        dev_change = float((post >= DEV).all(axis=1).mean() - (pre >= DEV).all(axis=1).mean())
        progress_change = float((_point_progress(post, options) - _point_progress(pre, options)).mean())
    target = view.rules.victory_points
    relative_lead = people[other].victory_points - max(p.victory_points for p in view.players if p.player_id != other)
    result = (
        people[actor].victory_points / target, relative_lead / target,
        float((after >= DEV).all() and not (before >= DEV).all()), road_site,
        float(own_progress[1] - own_progress[0]), pay_share, point_change, dev_change, progress_change,
    )
    return tuple(map(float, result))


@lru_cache(maxsize=1)
def load():
    record = json.loads(Path(__file__).with_name("coefficients.json").read_text())
    if tuple(record["features"]) != FEATURES or record["targets"] != ["focal", "recipient"]:
        raise ValueError("incompatible trade-pass model")
    return record


def predict(x, model):
    inputs = (np.asarray(x) - model["center"]) / model["scale"]
    return np.asarray(model["intercepts"]) + inputs @ np.asarray(model["slopes"])


def predict_features(public_features):
    """Apply the final fit to a stored public vector in FEATURES order."""
    return predict(public_features, load())


def veto(deltas):
    return bool(deltas[0] < 0.0 and deltas[1] > 0.0)


def explain(view, offer):
    x = features(view, offer)
    focal, recipient = predict(x, load())
    return {"features": dict(zip(FEATURES, x, strict=True)), "focal_send_minus_pass": float(focal),
            "recipient_send_minus_pass": float(recipient), "pass": veto((focal, recipient))}


def should_pass(view, offer):
    return veto(predict(features(view, offer), load()))
