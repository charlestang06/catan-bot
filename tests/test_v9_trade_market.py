"""Exercise the released V9 market on native and recorded player observations."""

import gzip
import json
from dataclasses import replace
from pathlib import Path

import pytest

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import Action, ResourceBelief, TradeOffer, VisibleEvent
from colonist_rl.dynamic_play import dynamic_v9_player
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner import PlannerPolicy, V9Policy
from colonist_rl.planner.turn_win_search import search_turn_win
from colonist_rl.planner.v9_neural_value import NeuralValuePolicy
from colonist_rl.planner.v9_robber import RobberPolicy
from colonist_rl.planner.v9_robber_neural_value import RobberNeuralValuePolicy
from colonist_rl.simulator import corrected_game
from colonist_rl.trades import validate_trade_offer

FIXTURES = Path(__file__).resolve().parents[1] / "docs/experiments/finish-protected-pricing"


def _root(stem):
    return view_from_dict(json.loads((FIXTURES / f"{stem}-root.json").read_text()))


@pytest.fixture(scope="module")
def red_trade_views():
    # In the turn-18 replay the recipient's private hand is unknown. These three
    # views fit both the public offer and the recipient's later request for brick.
    fixture = Path(__file__).with_name("fixtures") / "v9-three-for-one-public-views.json.gz"
    with gzip.open(fixture, "rt") as stream:
        return [view_from_dict(row) for row in json.load(stream)]


def test_surplus_three_for_one_is_accepted_on_the_recorded_recipient_views(red_trade_views):
    assert len(red_trade_views) == 3
    for view in red_trade_views:
        offer = view.context.offer
        assert offer.give == (0, 1, 0, 1, 1) and offer.receive == (1, 0, 0, 0, 0)
        assert view.hand[0] and view.hand[1] == 0
        assert PlannerPolicy().act(view).kind == "REJECT_TRADE"
        assert V9Policy().act(view).kind == "ACCEPT_TRADE"
        assert dynamic_v9_player().act(view).kind == "ACCEPT_TRADE"


def test_default_market_uses_neural_values_for_a_funded_incoming_trade():
    fixture = Path(__file__).with_name("fixtures") / "rival_purchase_port_offer.json.gz"
    with gzip.open(fixture, "rt") as stream:
        original = view_from_dict(json.load(stream))
    # Quote sheep for ore in an archived position where both hands can pay it.
    offer = replace(original.context.offer, give=(0, 0, 1, 0, 0), receive=(0, 0, 0, 0, 1))
    view = replace(original, context=replace(original.context, offer=offer))
    proposer = next(b for b in view.beliefs if b.player_id == offer.proposer)
    assert proposer.lower[2] >= 1 and view.hand[4] >= 1
    assert validate_trade_offer(offer, view, view.context)
    assert dynamic_v9_player("v9-dynamic-control").act(view).kind == "REJECT_TRADE"
    reply = dynamic_v9_player().act(view)
    assert reply is NeuralValuePolicy().act(view) and reply.kind == "ACCEPT_TRADE"


@pytest.mark.parametrize(
    "policy_type", [V9Policy, NeuralValuePolicy, RobberPolicy, RobberNeuralValuePolicy]
)
def test_stale_accept_menu_cannot_override_an_invalid_trade(policy_type, red_trade_views):
    view = red_trade_views[0]
    for stale in (
        replace(view, hand=(0, *view.hand[1:])),
        replace(view, context=replace(view.context, turn_owner=3)),
    ):
        assert any(move.kind == "ACCEPT_TRADE" for move in stale.legal_actions)
        assert not validate_trade_offer(stale.context.offer, stale, stale.context)
        assert policy_type().act(stale).kind == "REJECT_TRADE"


@pytest.mark.parametrize(
    "policy_type", [V9Policy, NeuralValuePolicy, RobberPolicy, RobberNeuralValuePolicy]
)
def test_accept_must_match_the_current_quote_when_its_id_is_present(policy_type, red_trade_views):
    view = red_trade_views[0]
    reject, accept = view.legal_actions
    stale = replace(view, legal_actions=(reject, replace(accept, offer_id="earlier-quote")))
    assert validate_trade_offer(stale.context.offer, stale, stale.context)
    assert policy_type().act(stale) is reject
    anonymous = replace(accept, offer_id=None)
    assert policy_type().act(replace(view, legal_actions=(reject, anonymous))) is anonymous


@pytest.mark.parametrize("policy_type", [V9Policy, RobberNeuralValuePolicy])
def test_no_offer_replaces_certain_winning_bank_road_sequence(policy_type):
    view = _root("winning")
    proof = search_turn_win(view).proof
    assert [a.kind for a in proof.route] == ["MARITIME_TRADE", "BUILD_ROAD"]
    policy = policy_type()
    assert policy.propose(view) is None
    assert policy.act(view) == proof.action


@pytest.mark.parametrize("policy_type", [V9Policy, RobberNeuralValuePolicy])
def test_known_proposer_winning_city_is_declined_before_the_quote(policy_type):
    game = corrected_game(cache_observations=True)
    game.reset(875020)
    seats = [HeuristicPolicy(i) for i in range(4)]
    for _ in range(299):
        view = game.observe()
        game.step(seats[view.player_id].act(view))
    offer = TradeOffer("public-win", 1, 0, (1, 0, 0, 0, 0), (0, 0, 0, 1, 0))
    incoming = game.offer_trade(offer)
    policy = policy_type()
    reply = policy.act(incoming)
    assert {"ACCEPT_TRADE", "REJECT_TRADE"} == {a.kind for a in incoming.legal_actions}
    assert reply.kind == "REJECT_TRADE" and policy.trade_counts["certain_win_veto"] == 1
    assert not game.step(reply).terminated
    game.assert_resource_conservation()


def test_partner_cannot_be_selected_when_receipt_is_impossible():
    view = _root("nonwinning")
    policy = V9Policy()
    offer = policy.propose(view)
    assert offer and validate_trade_offer(offer, view, view.context)
    p = next(p for p in view.players if p.player_id == offer.recipient)
    # Alone at the table with an empty hand, this recipient cannot fund any offer.
    empty = (0,) * 5
    view = replace(
        view,
        context=replace(view.context, eligible_partners=(p.player_id,)),
        players=tuple(replace(q, resource_count=0) if q == p else q for q in view.players),
        beliefs=tuple(b for b in view.beliefs if b.player_id != p.player_id)
        + (ResourceBelief(p.player_id, empty, empty, empty, empty, True),),
    )
    assert policy.propose(view) is None


def test_public_reply_updates_once_even_if_called_more_than_once():
    view = _root("nonwinning")
    policy = V9Policy()
    offer = policy.propose(view)
    assert offer
    assert 0 < policy.trade_quote.acceptance <= policy.trade_quote.fundable
    event = VisibleEvent(view.context.version + 2, "REJECT_TRADE", offer.recipient)
    later = replace(
        view, context=replace(view.context, version=event.sequence), events=(*view.events, event)
    )
    policy.propose(later)
    first_prior = dict(policy._reply_prior)
    policy.propose(later)
    assert policy.trade_counts["observed_replies"] == 1
    assert policy._reply_prior == first_prior


def test_unrelated_event_does_not_label_a_rejection():
    view = _root("nonwinning")
    policy = V9Policy()
    offer = policy.propose(view)
    wrong_seat = next(
        q.player_id for q in view.players if q.player_id not in (offer.recipient, view.player_id)
    )
    event = VisibleEvent(view.context.version + 2, "REJECT_TRADE", wrong_seat)
    later = replace(
        view,
        context=replace(
            view.context,
            kind="PRE_ROLL",
            version=event.sequence,
            turn_number=view.context.turn_number + 1,
        ),
        events=(*view.events, event),
        legal_actions=(Action("ROLL"),),
    )
    assert policy.propose(later) is None and policy.trade_counts["observed_replies"] == 0
