from dataclasses import replace

from colonist_rl.contracts import Action, Building, DecisionContext, ResourceBelief, TradeOffer
from colonist_rl.incoming_trade_risk import (
    IncomingTradeRiskPolicy,
    assess_incoming,
    protect_against_winning_trade,
)
from colonist_rl.simulator import corrected_game


def _view():
    env = corrected_game()
    view = env.reset(7)
    # The proposer has an exact public 2 wheat / 2 ore hand plus one wood.
    # The offer gains the third ore for an immediate winning city.
    offer = TradeOffer("case", 1, 0, (1, 0, 0, 0, 0), (0, 0, 0, 0, 1))
    hand = (0, 0, 0, 0, 1)
    known = (1, 0, 0, 2, 2)
    return replace(
        view,
        player_id=0,
        hand=hand,
        buildings=(Building(0, 0), Building(21, 1)),
        context=DecisionContext("TRADE_RESPONSE", 0, 1, 24, has_rolled=True, offer=offer),
        legal_actions=(
            Action("REJECT_TRADE", offer_id="case"),
            Action("ACCEPT_TRADE", offer_id="case"),
        ),
        players=tuple(
            replace(
                p,
                victory_points=9 if p.player_id == 1 else 2,
                resource_count={0: 1, 1: 5}.get(p.player_id, 0),
            )
            for p in view.players
        ),
        beliefs=(ResourceBelief(1, known, known, known, (0,) * 5, exact=True),),
    )


class _Take:
    def act(self, view):
        return view.legal_actions[-1]


def test_accepting_can_unlock_the_proposers_winning_city():
    view = _view()
    assessment = assess_incoming(view)
    assert assessment.hands == 1
    assert assessment.new_win_share == 1
    assert IncomingTradeRiskPolicy(parent=_Take()).act(view) is view.legal_actions[0]


def test_high_score_veto_can_reject_an_offer_that_opens_no_new_points():
    view = _view()
    view = replace(view, buildings=tuple(b for b in view.buildings if b.owner != 1))
    assert assess_incoming(view).new_win_share == 0
    assert IncomingTradeRiskPolicy(parent=_Take()).act(view) is view.legal_actions[1]
    assert (
        IncomingTradeRiskPolicy(parent=_Take(), response="score").act(view) is view.legal_actions[0]
    )


def test_particle_moments_are_not_used_for_the_proposers_estimate():
    view = _view()
    poisoned = replace(view.beliefs[0], expected=(999,) * 5, variance=(999,) * 5)
    assert assess_incoming(view) == assess_incoming(replace(view, beliefs=(poisoned,)))


def test_gui_trade_response_requires_public_evidence_of_a_winning_build():
    view = _view()
    accept = view.legal_actions[-1]
    assert protect_against_winning_trade(view, accept) is view.legal_actions[0]
    # The same high score and exact price with one unaccounted-for wheat
    # doesn't guarantee the buyer can upgrade a settlement after trading.
    uncertain = replace(view.beliefs[0], lower=(1, 0, 0, 1, 2), upper=(2, 1, 1, 2, 3), exact=False)
    assert protect_against_winning_trade(replace(view, beliefs=(uncertain,)), accept) is accept
    no_city = replace(view, buildings=tuple(b for b in view.buildings if b.owner != 1))
    assert protect_against_winning_trade(no_city, accept) is accept


def test_gui_can_trade_when_proposer_already_holds_a_visible_winning_build():
    view = _view()
    known = (1, 0, 0, 2, 3)
    view = replace(
        view,
        beliefs=(ResourceBelief(1, known, known, known, (0,) * 5, exact=True),),
        players=tuple(
            replace(p, resource_count=sum(known)) if p.player_id == 1 else p for p in view.players
        ),
    )
    assert protect_against_winning_trade(view, view.legal_actions[1]) is view.legal_actions[1]
