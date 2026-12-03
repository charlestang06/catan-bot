"""Seed randomized heuristic ties from current public state across all experiment arms.

Project only for generating jitter. The planner, finish proofs, feature extractors
and reply policies still see their full unmodified actor observation.
"""
from dataclasses import replace

from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner import public_turn_planner

_original_seed = public_turn_planner._seed
_original_heuristic_act = HeuristicPolicy.act


def strategic_seed(view, seed, domain):
    offer = view.context.offer
    if offer is not None:
        offer = replace(offer, offer_id="offer")
    ctx = replace(view.context, version=0, offer=offer)
    actions = tuple(replace(a, offer_id="offer") if a.offer_id is not None else a
                    for a in view.legal_actions)
    # Decisions retain events. For jitter the complete current public economic,
    # physical, belief and menu state suffices. This also avoids the event cache
    # limit dropping a different oldest event after an extra rejection.
    return _original_seed(replace(view, events=(), context=ctx, legal_actions=actions), seed, domain)


def reply_act(policy, view):
    if view.context.offer is not None:
        # Today's supplied heuristic gives fixed scores to accept and reject.
        # Keep any response jitter independent of the extra window's ordinal.
        policy.rng.seed(strategic_seed(view, 199105933, "heuristic-reply"))
    return _original_heuristic_act(policy, view)


def install_coupling():
    public_turn_planner._seed = strategic_seed
    HeuristicPolicy.act = reply_act
