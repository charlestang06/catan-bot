"""Verify the V13.1 entry points with the model boundary stubbed out."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from catan_bot.adapters.colonist import bridge
from catan_bot.adapters.colonist.v13_live import LiveV13
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import (
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    Road,
    TradeOffer,
)
from catan_bot.dynamic_market import Quote, QuoteRequest, TurnHistory


def _policy(version):
    return LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None), None, None, None, None,
                   exact_offers=True, version=version)


def _view():
    return Observation(
        0, BoardSpec.from_hexes([(0, 0)], ["WHEAT"], [8]), RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 6, has_rolled=True, eligible_partners=(1, 2, 3)),
        tuple(PublicPlayer(i, 4, n, 0) for i, n in enumerate((6, 5, 0, 0))),
        (2, 2, 1, 1, 0), ZERO, (Building(0, 0), Building(4, 1)), (Road(0, 0), Road(2, 1)), 0,
        (Action("BUILD_ROAD", 1), Action("END_TURN")),
    )


def test_only_candidate_claims_a_funded_race_before_posting():
    view = _view()
    ask = QuoteRequest((1,), (1, 0, 0, 0, 0), (0, 0, 0, 0, 2))
    control = _policy("v13")
    control._native_quote = lambda *args, **kwargs: ask
    assert control.propose_quote(view, TurnHistory(3)) == ask
    candidate = _policy("v13.1")
    assert candidate.propose_quote(view, TurnHistory(3)) is None
    road = candidate.act(view)
    assert road == view.legal_actions[0]
    followup = replace(
        view, roads=(*view.roads, Road(1, 0)), hand=(1, 1, 1, 1, 0),
        legal_actions=(Action("BUILD_SETTLEMENT", 2), view.legal_actions[-1]),
    )
    assert candidate.propose_quote(followup, TurnHistory(3)) is None
    assert candidate.act(followup) == followup.legal_actions[0]
    assert candidate.finish_game(1)["policy"] == "v13.1"


def test_prepared_quote_reranked_once_against_fresh_observation():
    view = replace(_view(), hand=(0, 0, 2, 2, 1), legal_actions=(Action("END_TURN"),))
    policy = _policy("v13.1")
    native = QuoteRequest((1,), (0, 0, 0, 1, 0), (0, 0, 0, 0, 2))
    policy._prepared_trade = lambda *args: (native, None)
    audit = []
    policy.replay_audit = lambda event, data: audit.append(event)
    assert policy.propose_quote(view, TurnHistory(3)) == replace(native, give=(0, 0, 2, 0, 0))
    assert audit == ["prepared_trade_used", "v13_1_offer"]


def test_do_not_sell_the_winning_ore_on_either_side_of_an_invitation():
    view = _view()
    ore, sheep = (0, 0, 0, 0, 1), (0, 0, 1, 0, 0)
    rival = replace(view.players[1], victory_points=9)
    view = replace(view, hand=ore, bank=(19, 19, 18, 17, 16),
                   players=(view.players[0], rival, *view.players[2:]))
    policy = _policy("v13.1")
    policy.hand_memory.floors = {1: (0, 0, 1, 2, 2)}
    invite = Quote("q", 6, 0, 0, (1,), ore, sheep)
    assert policy.choose_visible_deal(view, invite, (1,), ()) is None
    offer = TradeOffer("reply", 1, 0, sheep, ore)
    accept, reject = (Action(k, offer_id="reply") for k in ("ACCEPT_TRADE", "REJECT_TRADE"))
    reply = replace(view, context=DecisionContext("TRADE_RESPONSE", 0, 1, 7, offer=offer),
                    legal_actions=(accept, reject))
    policy._native_reply = lambda *args, **kwargs: accept
    assert policy.reply_to_offer(reply, allow_counter=True) == reject
    policy.hand_memory.floors.clear()
    assert policy.reply_to_offer(reply, allow_counter=True) == accept


def test_bridge_forwards_one_policy_to_every_reload(monkeypatch):
    pytest.importorskip("websockets")
    calls = []

    async def run(endpoint, match, arguments, *, repeat):
        calls.append((arguments, repeat))

    monkeypatch.setattr(bridge, "_run", run)
    monkeypatch.setattr(bridge, "chrome_endpoint", lambda *args: "test")
    bridge.main(["--policy", "v13.1", "--", "--resume"])
    assert calls == [(["--policy", "v13.1", "--resume"], False)]
    with pytest.raises(SystemExit):
        bridge.main(["--policy", "v13.1", "--", "--policy=v13"])


def test_hidden_stock_does_not_erase_a_demonstrated_rival_hand_at_proposal_or_checkout():
    from catan_bot.adapters.colonist.canvas_ledger import CanvasOffer, CanvasPlayer
    from catan_bot.adapters.colonist.canvas_market import CanvasMarket
    from catan_bot.adapters.colonist.logs import normalize_snapshot

    policy = _policy("v13.1")
    view = _view()
    ore, sheep = (0, 0, 0, 0, 1), (0, 0, 1, 0, 0)
    view = replace(
        view,
        hand=ore,
        players=tuple(PublicPlayer(i, 9 if i == 1 else 4, n, 0)
                      for i, n in enumerate((1, 5, 1, 1))),
        bank=(19, 17, 17, 17, 17),
        bank_lower_bound=(19, 17, 17, 17, 16),
        legal_actions=(Action("END_TURN"),),
    )
    policy.hand_memory.floors = {1: (0, 0, 1, 2, 2), 2: sheep}
    # Native allocation cannot use this memory with its current estimate.
    assert policy._required_hands(view, {}) == {}
    ask = QuoteRequest((1,), ore, sheep)
    policy._native_quote = lambda *args, **kwargs: ask
    assert policy.propose_quote(view, TurnHistory(3)) is None
    # A guaranteed stock contradicting the stale memory must invalidate it.
    assert policy.propose_quote(replace(view, bank_lower_bound=view.bank), TurnHistory(3)) == ask
    ask = replace(ask, audience=(1, 2))
    assert policy.propose_quote(view, TurnHistory(3)) == ask

    ids = {"red": 0, "blue": 1, "green": 2, "orange": 3}
    market = CanvasMarket(policy)
    parent = CanvasOffer("red", ore, sheep, (), row_id="q")
    ledger = SimpleNamespace(
        players=tuple(CanvasPlayer(color, seat == 0, 4, view.players[seat].resource_count,
                                   0, 0, 0, name=color) for color, seat in ids.items()),
        feed=normalize_snapshot(()),
        offers=(replace(parent, willing=(("blue", (1, 1)), ("green", (2, 2)))),),
    )
    market.proposal = ask
    market.posted(view, Action("OFFER_TRADE", give=ore, receive=sheep), parent, feed=ledger.feed)

    def choose(view, legal, **kwargs):
        assert legal == [["cancel"], ["confirm", {"partner": 2}]]
        return legal[1]

    policy._request = choose
    action, point = market.select_live_deal(view, ledger, ids)
    assert action.kind == "FINALIZE_TRADE" and action.partner == 2 and point == (2, 2)
    quote = Quote("q", 6, 0, 0, ask.audience, ore, sheep)
    assert policy.choose_visible_deal(view, quote, (1,), ()) is None
    risky_counter = TradeOffer("revision", 1, 0, sheep, ore)
    assert policy.choose_visible_deal(view, quote, (), (risky_counter,)) is None
