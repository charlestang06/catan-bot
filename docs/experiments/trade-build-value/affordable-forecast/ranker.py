"""Condition frozen next-spend probabilities on what the active hand can buy now."""

import numpy as np
from candidate import FEATURES, KINDS, _scores, learned_weights
from learned_trade import build_kinds, hand_after_trade, spend_options


def terms(offer):
    return offer.recipient, offer.give, offer.receive


class AffordableRanker:
    def __init__(self, tracker):
        self.tracker = tracker
        self.differences = {}

    def fallback(self, view):
        offers, full, learned, details = _scores(view, "history", self.tracker)
        if not offers:
            return None
        scale = learned_weights()[FEATURES.index("new_point_build")]
        options = spend_options(view)
        payouts = {}
        for price, (_, p, delta) in details.items():
            after = hand_after_trade(view.hand, *price)
            payable = build_kinds(after, options)
            retained = np.asarray([*(kind in payable for kind in KINDS), True])
            adjusted = np.where(retained, p, 0.0)
            adjusted /= adjusted.sum()
            payouts[price] = (float(adjusted @ delta), adjusted, sorted(payable))
        score = learned + scale * np.asarray([payouts[o.give, o.receive][0] for o in offers])
        previous, selected = int(np.argmax(full)), int(np.argmax(score))
        if previous != selected:
            choices = {}
            for key, i in (("original", previous), ("conditioned", selected)):
                offer = offers[i]
                price = offer.give, offer.receive
                payoff, p, delta = details[price]
                changed_value, conditioned, payable = payouts[price]
                choices[key] = dict(terms=terms(offer), immediately_payable=payable,
                                    p=p.tolist(), p_conditioned=conditioned.tolist(),
                                    payoff=payoff, payoff_conditioned=changed_value,
                                    score=float(full[i]), score_conditioned=float(score[i]),
                                    delta_by_kind=delta.tolist())
            self.differences[view.context.turn_number] = dict(hand=view.hand, safe_offers=len(offers),
                                                              choices=choices)
        return offers[selected]
