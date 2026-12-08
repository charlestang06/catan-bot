"""Actor-visible price, stop and conditional audience features for production negotiations."""

from dataclasses import dataclass

import numpy as np
import torch

from ..e2e_game import _PRICES
from .audience import public_features

ZERO = (0,) * 5
TERMS = tuple(
    (give, take)
    for give in _PRICES
    for take in _PRICES
    if not any(a * b for a, b in zip(give, take))
)
TERM_ID = {pair: i for i, pair in enumerate(TERMS)}
_GIVE = np.asarray([p[0] for p in TERMS], dtype=np.float32)
_TAKE = np.asarray([p[1] for p in TERMS], dtype=np.float32)
_COST = np.asarray(
    [(1, 1, 1, 1, 0), (0, 0, 0, 2, 3), (1, 1, 0, 0, 0), (0, 0, 1, 1, 1)], dtype=np.float32
)


@dataclass
class PriceMenu:
    public: torch.Tensor
    order: tuple
    ids: np.ndarray
    eligible: torch.Tensor
    features: torch.Tensor

    def audience(self, index):
        from .audience import AudienceInput

        features = self.public.clone()
        give, take = TERMS[self.ids[index]]
        features[:, 20:25] = torch.tensor(give) / 2
        features[:, 25:30] = torch.tensor(take) / 2
        return AudienceInput(features, self.eligible[index], self.order)


def price_menu(view, history):
    """Enumerate each affordable exchange once, masking already-contacted seats for that price."""
    case = public_features(view, ZERO, ZERO, history.remaining, view.context.eligible_partners)
    hand = np.asarray(view.hand, dtype=np.float32)
    legal = np.broadcast_to(case.eligible.numpy(), (len(TERMS), 3)).copy()
    legal[(_GIVE > hand).any(axis=1)] = False
    for seat, give, take in history.attempted | history.declined:
        i = TERM_ID.get((tuple(give), tuple(take)))
        if i is not None and seat in case.order:
            legal[i, case.order.index(seat)] = False
    ids = np.flatnonzero(legal.any(1))
    give, take, eligible = _GIVE[ids], _TAKE[ids], legal[ids]
    after = hand - give + take
    pre = np.maximum(0, _COST - hand).sum(-1)
    post = np.maximum(0, _COST[None] - after[:, None]).sum(-1)
    rival = case.features.numpy()
    # These are public beliefs about the three rivals in clockwise seat order.
    exp, upper = rival[:, 48:53] * 8, rival[:, 58:63] * 8
    demand = np.maximum(0, take[:, None] - exp[None]).sum(-1)
    feasible = (take[:, None] <= upper[None]).all(-1)
    price = np.concatenate(
        (
            give / 2,
            take / 2,
            after / 8,
            after.clip(0, 2) / 2,
            np.broadcast_to(pre, (len(ids), 4)) / 3,
            post / 3,
            (post == 0),
            eligible,
            demand / 2,
            feasible,
            np.broadcast_to(rival[:, 33], eligible.shape) * eligible,
            (give.sum(1) / 2)[:, None],
            (take.sum(1) / 2)[:, None],
        ),
        axis=1,
    )
    return PriceMenu(
        case.features,
        case.order,
        ids,
        torch.from_numpy(eligible),
        torch.tensor(price, dtype=torch.float32),
    )
