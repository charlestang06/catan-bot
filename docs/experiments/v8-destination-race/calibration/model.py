"""A shared correction for seat-specific probabilities of spending on a reachable site."""

import json
import sys
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from colonist_rl.planner.opening_portfolios import _vertex_pips
from colonist_rl.planner.road_continuation import _distances
from colonist_rl.settlement_sites import settlement_exclusion

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "forecast"))
from race import predict as structural

FEATURES = (
    "log_structural_odds",
    "event",
    "own_exact",
    "own_adjacent",
    "rival_adjacent",
    "roads",
    "hand",
    "acting_next",
    "quality",
    "can_buy_now",
)


@lru_cache(maxsize=8)
def geometry(v):
    blocked = settlement_exclusion(v.board, v.buildings)
    pips = _vertex_pips(v, suppress_robber=False)
    return (
        blocked,
        [sum(p) for p in pips],
        [
            _distances(replace(v, player_id=q), v.roads, min(3, v.players[q].roads_left))
            for q in range(4)
        ],
    )


def features(view, site):
    raw = structural(view, site)
    probs = np.array(raw["exact"] + raw["adjacent"] + [raw["open"]])
    blocked, pips, reach = geometry(view)
    nearby = {x for e in view.board.edges if site in e for x in e if x != site} - blocked
    data = np.zeros((9, len(FEATURES)))
    raw_odds = np.log((probs[:-1] + 0.002) / (probs[-1] + 0.002))
    for i in range(8):
        q = i % 4
        own = q == view.player_id
        vertices = nearby if i >= 4 else {site}
        distance = min((reach[q].get(x, 4) for x in vertices), default=4)
        quality = max((pips[x] for x in vertices if reach[q].get(x, 4) == distance), default=0)
        now = (
            own
            and view.context.turn_owner == q
            and view.context.kind == "PLAY_TURN"
            and view.context.has_rolled
            and not (len(view.legal_actions) == 1 and view.legal_actions[0].kind == "END_TURN")
            and distance == 0
            and all((view.hand[j] >= 1) for j in range(4))
            and view.players[q].settlements_left > 0
        )
        data[i] = [
            raw_odds[i],
            1,
            own and i < 4,
            own and i >= 4,
            not own and i >= 4,
            distance / 2,
            min(12, view.players[q].resource_count) / 6,
            view.context.turn_owner == q,
            (quality - 6) / 6,
            now,
        ]
    return probs, data


def distribution(x, beta):
    logits = x @ beta
    exp = np.exp(logits - np.max(logits, axis=-1, keepdims=True))
    return exp / exp.sum(axis=-1, keepdims=True)


@lru_cache(maxsize=1)
def fitted():
    return np.array(json.loads((HERE / "weights.json").read_bytes())["weights"])


def predict(view, site, *, seat=None):
    """Public eight-turn outcome probabilities in absolute seating order."""
    _, x = features(view, site)
    p = distribution(x, fitted())
    who = view.player_id if seat is None else seat
    exact, adj = p[:4], p[4:8]
    rival_exact = float(sum(exact[q] for q in range(4) if q != who))
    rival_adj = float(sum(adj[q] for q in range(4) if q != who))
    return {
        "exact": exact.tolist(),
        "adjacent": adj.tolist(),
        "open": float(p[-1]),
        "own_exact": float(exact[who]),
        "own_adjacent": float(adj[who]),
        "rival_exact": rival_exact,
        "rival_adjacent": rival_adj,
        "rival_first": rival_exact + rival_adj,
    }
