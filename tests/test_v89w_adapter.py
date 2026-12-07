from collections import Counter
from dataclasses import replace
from types import SimpleNamespace

from colonist_rl.adapters.v89w import V89wPlayer
from colonist_rl.contracts import Action, TradeOffer
from colonist_rl.dynamic_market import TurnHistory


def test_v89w_uses_best_legal_root(monkeypatch):
    player = V89wPlayer.__new__(V89wPlayer)
    player.counts = Counter()
    legal = Action("END_TURN")
    monkeypatch.setattr(player, "_convert", lambda move, _: move)
    view = SimpleNamespace(legal_actions=(legal,))
    assert player._ordinary(view, [Action("BUILD_ROAD", target=1), legal], None) == legal
    assert player.counts["ranked_legal_alternative"] == 1


def test_v89w_routes_quote_reply_and_funded_settlement(monkeypatch):
    player = V89wPlayer.__new__(V89wPlayer)
    player.turn = None
    player.last_post = None
    player.spent = set()
    player.counts = Counter()
    give, receive = (1, 0, 0, 0, 0), (0, 1, 0, 0, 0)
    player.bridge = SimpleNamespace(unpack_bundle={1: give, 32: receive}.__getitem__)
    offer = TradeOffer("quote", 0, 2, give, receive)
    accept = Action("ACCEPT_TRADE", offer_id=offer.offer_id)
    reject = Action("REJECT_TRADE", offer_id=offer.offer_id)
    context = SimpleNamespace(turn_number=1, eligible_partners=(1, 2, 3),
                              kind="TRADE_RESPONSE", offer=offer)
    view = SimpleNamespace(context=context, legal_actions=(reject, accept))
    calls = []

    def decision(view, kind, **kwargs):
        calls.append((kind, kwargs))
        return {
            "proposal_search": ([("OFFER_TRADE", 1, 32, -1)], None),
            "reply": (("ACCEPT_TRADE", -1, -1, -1), None),
            "settlement": (("CONFIRM_TRADE", 2, -1, -1), None),
        }[kind]

    monkeypatch.setattr(player, "_decision", decision)
    quote = player.propose_quote(view, TurnHistory(3, frozenset({(1, give, receive)})))
    assert (quote.audience, quote.give, quote.receive) == ((2, 3), give, receive)
    assert player.act(view) == accept
    assert player.choose_partner(view, offer, (2,)) == 2
    assert calls == [
        ("proposal_search", {"offer": True}),
        ("reply", {"phase": "DECIDE_TRADE", "quote": offer}),
        ("settlement", {"phase": "DECIDE_ACCEPTEES", "quote": offer, "willing": (2,)}),
    ]


def test_v89w_native_state_redacts_rival_cards_and_deck_order():
    import pytest

    from colonist_rl.adapters.v89w import MODEL, home
    from colonist_rl.simulator import corrected_game

    installation = home()
    if not (installation / MODEL).is_file() or not (installation / "catan_engine.so").is_file():
        pytest.skip("pinned v89w engine is optional")

    env = corrected_game()
    view = env.reset(seed=821771)
    seat = view.player_id
    rival = (seat + 1) % 4
    referee = env.game.state
    referee.player_state[f"P{rival}_WOOD_IN_HAND"] = 1
    referee.player_state[f"P{rival}_KNIGHT_IN_HAND"] = 1
    referee.development_listdeck.remove("KNIGHT")
    view = replace(view, players=tuple(
        replace(p, resource_count=1, development_count=1) if p.player_id == rival else p
        for p in view.players
    ), development_cards_remaining=24)
    player = V89wPlayer(env, seat)
    before = player._state(view)[0].snapshot()

    referee.player_state[f"P{rival}_WOOD_IN_HAND"] = 0
    referee.player_state[f"P{rival}_ORE_IN_HAND"] = 1
    referee.player_state[f"P{rival}_KNIGHT_IN_HAND"] = 0
    referee.player_state[f"P{rival}_VICTORY_POINT_IN_HAND"] = 1
    referee.player_state[f"P{rival}_ACTUAL_VICTORY_POINTS"] += 1
    referee.development_listdeck.reverse()
    after = player._state(view)[0].snapshot()

    assert before == after
