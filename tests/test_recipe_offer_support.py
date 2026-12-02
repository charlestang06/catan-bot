from dataclasses import replace

from colonist_rl.contracts import Action, Building, DecisionContext, ResourceBelief
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.simulator import corrected_game
from colonist_rl.trades import validate_trade_offer
from tools.trade_offer_support_study import RecipeOfferOpponent, recipe_offer


def _late_offer_view():
    view = corrected_game().reset(17)
    recipient = (0, 1, 0, 0, 2)
    return replace(
        view,
        player_id=0,
        context=DecisionContext("PLAY_TURN", 0, 0, 24, has_rolled=True, eligible_partners=(1,)),
        hand=(1, 0, 0, 2, 1),
        buildings=(Building(0, 0), Building(21, 1)),
        legal_actions=(Action("END_TURN"),),
        players=tuple(
            replace(p, resource_count={0: 4, 1: 3}.get(p.player_id, 0)) for p in view.players
        ),
        beliefs=(ResourceBelief(1, recipient, recipient, recipient, (0,) * 5, exact=True),),
    )


def test_recipe_offer_exchanges_one_wood_for_two_ore_to_complete_a_city():
    view = _late_offer_view()
    offer = recipe_offer(view)
    assert offer is not None
    assert offer.recipient == 1
    assert offer.give == (1, 0, 0, 0, 0)
    assert offer.receive == (0, 0, 0, 0, 2)
    assert validate_trade_offer(offer, view, view.context)


def test_recipe_offer_uses_bounds_instead_of_particle_moments():
    view = _late_offer_view()
    poisoned = replace(view.beliefs[0], expected=(999,) * 5, variance=(999,) * 5)
    assert recipe_offer(view) == recipe_offer(replace(view, beliefs=(poisoned,)))
    impossible = replace(poisoned, lower=(0, 3, 0, 0, 0), upper=(0, 3, 0, 0, 0))
    assert recipe_offer(replace(view, beliefs=(impossible,))) is None


def test_recipe_offer_preserves_a_purchase_that_is_already_legal():
    view = replace(
        _late_offer_view(),
        hand=(1, 0, 1, 2, 1),
        legal_actions=(Action("BUY_DEVELOPMENT_CARD"), Action("END_TURN")),
    )
    offer = recipe_offer(view)
    assert offer is not None
    assert offer.give[2] == 0
    assert offer.give[3] <= 1
    assert offer.give[4] == 0


def test_proposal_swap_preserves_heuristic_randomness_on_the_same_view():
    view = _late_offer_view()
    baseline = HeuristicPolicy(3)
    rich = RecipeOfferOpponent(3)
    baseline.propose(view)
    rich.propose(view)
    assert baseline.rng.getstate() == rich.rng.getstate()


def test_asymmetric_recipe_offer_transfers_exact_cards_once():
    from test_simulator import grant, play_to_main

    env = corrected_game()
    proposer = play_to_main(env).player_id
    recipient = (proposer + 1) % 4
    own, their = (1, 0, 0, 2, 1), (0, 1, 0, 0, 2)
    for seat in range(4):
        wanted = own if seat == proposer else their if seat == recipient else (0,) * 5
        grant(env, seat, tuple(n - h for n, h in zip(wanted, env.observe(seat).hand)))

    view = env.observe()
    offer = recipe_offer(view)
    assert offer is not None and offer.recipient == recipient
    assert offer.give == (1, 0, 0, 0, 0)
    assert offer.receive == (0, 0, 0, 0, 2)
    pending = env.offer_trade(offer)
    assert env.observe(proposer).hand == own and pending.hand == their
    accept = next(action for action in pending.legal_actions if action.kind == "ACCEPT_TRADE")
    env.step(accept)
    assert env.observe(proposer).hand == (0, 0, 0, 2, 3)
    assert env.observe(recipient).hand == (1, 1, 0, 0, 0)
    env.assert_resource_conservation()
