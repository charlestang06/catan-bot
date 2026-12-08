"""Public context, current legal reply scores and discard masks for the market head."""

import numpy as np

from ..contracts import RESOURCES, ZERO
from ..race_ssl import _POINT_BUILDS, _geometry_recipes
from .graph import _board

TASKS = ("quote", "reply", "discard", "partner")
BUY = (
    "BUILD_SETTLEMENT",
    "BUILD_CITY",
    "BUILD_ROAD",
    "BUY_DEVELOPMENT_CARD",
    "MARITIME_TRADE",
    "END_TURN",
)


def seat_context(view, logits, win, kind, remaining):
    observed = view.players
    own = view.player_id
    graph = _board(view.board)
    production = np.zeros(5, dtype=np.float32)
    for b in view.buildings:
        if b.owner == own:
            production += b.level * graph.production[graph.vertex_offset + b.vertex]
    recipe = _geometry_recipes(view, own)
    own_vp = view.own_victory_points
    conditions = [g in recipe for g in _POINT_BUILDS.values()]
    gap = [
        sum(max(0, c - h) for c, h in zip(g, view.hand, strict=True))
        for g in _POINT_BUILDS.values()
    ]
    legal = {a.kind for a in view.legal_actions}
    best = view.legal_actions[int(np.argmax(logits))].kind
    give, take = ZERO, ZERO
    if view.context.offer is not None:
        give, take = view.context.offer.for_player(own)
    return np.asarray(
        [
            *(kind == t for t in TASKS),
            remaining / 3,
            view.context.turn_number / 100,
            own_vp / 10,
            view.context.discard_remaining / 8,
            *(x / 8 for x in view.hand),
            *(x / 4 for x in view.development),
            *production / 6,
            *(x / 2 for x in give),
            *(x / 2 for x in take),
            *conditions,
            *(x / 5 for x in gap),
            *(k in legal for k in BUY),
            *(k == best for k in BUY),
            *win / 5,
            *(
                x
                for i in range(1, 4)
                for x in (
                    observed[(own + i) % 4].victory_points / 10,
                    observed[(own + i) % 4].resource_count / 12,
                    observed[(own + i) % 4].development_count / 5,
                    observed[(own + i) % 4].longest_road / 12,
                )
            ),
        ],
        dtype=np.float32,
    )


def base_options(view, logits, kind):
    base = np.zeros(5, dtype=np.float32)
    mask = np.zeros(5, dtype=bool)
    if kind == "reply":
        for a, l in zip(view.legal_actions, logits, strict=True):
            j = int(a.kind == "ACCEPT_TRADE")
            assert a.kind in {"ACCEPT_TRADE", "REJECT_TRADE"} and not mask[j]
            base[j] = l
            mask[j] = True
    if kind == "discard":
        for a, l in zip(view.legal_actions, logits, strict=True):
            assert a.kind == "DISCARD_RESOURCE"
            j = RESOURCES.index(a.resource)
            assert not mask[j]
            base[j] = l
            mask[j] = True
    return base, mask


def state(view, representation, kind, remaining):
    latent, legal, win = representation
    x = np.concatenate([latent, seat_context(view, legal, win, kind, remaining)]).astype(np.float32)
    base, mask = base_options(view, legal, kind)
    return x, base, mask, win
