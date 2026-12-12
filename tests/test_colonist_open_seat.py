from concurrent.futures import Future
from contextlib import ExitStack
from dataclasses import replace
from random import Random
from types import SimpleNamespace

import pytest

from catan_bot.adapters.colonist import canvas_market, v13_live
from catan_bot.adapters.colonist.canvas_development import DevelopmentTurn
from catan_bot.adapters.colonist.canvas_ledger import CanvasOffer, CanvasPlayer
from catan_bot.adapters.colonist.canvas_market import CanvasMarket
from catan_bot.adapters.colonist.canvas_turn import CanvasReceipts
from catan_bot.adapters.colonist.decision import policy_observation
from catan_bot.adapters.colonist.hand_memory import OpponentHandMemory
from catan_bot.adapters.colonist.logs import normalize_snapshot
from catan_bot.adapters.colonist.open_seat import (
    OpenSeatBoard,
    discard_menu,
    open_seat_state,
    public_hand_sample,
)
from catan_bot.adapters.colonist.v13_live import LiveV13
from catan_bot.adapters.errors import PerceptionError
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import (
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    TradeOffer,
    VisibleEvent,
)
from catan_bot.dynamic_market import Quote, QuoteRequest, TurnHistory


@pytest.mark.parametrize("error", [FileNotFoundError("scorer graph"), ValueError("scorer checksum")])
def test_v13_uses_native_trade_when_scorer_is_missing(monkeypatch, error):
    def native_trade_identity(*, model_name):
        raise error

    def import_module(name):
        if name.endswith(".native_singleton_buyer"):
            return SimpleNamespace(native_trade_identity=native_trade_identity, VALUE_GPTQ="value")
        return SimpleNamespace(view_from_dict=None)

    monkeypatch.setattr(v13_live, "import_module", import_module)
    if isinstance(error, ValueError):
        with pytest.raises(ValueError, match="scorer checksum"):
            v13_live._released_review("release")
        return

    review, identity = v13_live._released_review("release")
    native_offer = object()
    assert review(None, None, (), (), native_offer, {}) == (native_offer, "model_unavailable")
    assert identity == {"status": "model_unavailable"}


def test_v13_starts_and_closes_single_scorer_with_the_session(monkeypatch):
    calls = []
    service = SimpleNamespace(close=lambda: calls.append("close"))

    def prime(*, model_name):
        calls.append(model_name)
        return service

    def import_module(name):
        if name.endswith(".native_singleton_buyer"):
            expected = {"manifest_sha256": "release", "checkpoint_sha256": "weights"}
            return SimpleNamespace(
                native_trade_identity=lambda **_: expected.copy(), SERVICE_ID=expected, VALUE_GPTQ="value",
            )
        if name.endswith(".compact_native_trade"):
            return SimpleNamespace(prime_native_trade=prime)
        return SimpleNamespace(view_from_dict=None)

    monkeypatch.setattr(v13_live, "import_module", import_module)
    with ExitStack() as cleanup:
        _, identity = v13_live._released_review("release", cleanup=cleanup)
        assert identity == {"manifest_sha256": "release", "checkpoint_sha256": "weights"}
    assert calls == ["value", "close"]


@pytest.mark.parametrize(("manifest", "checkpoint", "error"), [
    (v13_live._REBUILT_VALUE_SERVICE, "weights", None),
    ("unknown build", "weights", "approved builds"),
    (v13_live._REBUILT_VALUE_SERVICE, "wrong weights", "audited checkpoint"),
])
def test_v13_browser_checks_the_rebuilt_scorer_fingerprint(monkeypatch, manifest, checkpoint, error):
    observed = {"manifest_sha256": manifest, "checkpoint_sha256": checkpoint}
    buyer = SimpleNamespace(
        native_trade_identity=lambda **_: observed,
        SERVICE_ID={"manifest_sha256": "release", "checkpoint_sha256": "weights"},
        VALUE_GPTQ="value",
    )

    def import_module(name):
        return buyer if name.endswith(".native_singleton_buyer") else SimpleNamespace(view_from_dict=None)

    monkeypatch.setattr(v13_live, "import_module", import_module)
    if error:
        with pytest.raises(ValueError, match=error):
            v13_live._released_review("release")
    else:
        _, identity = v13_live._released_review("release")
        assert identity == {**observed, "service_build": "browser-rebuild"}


def _view():
    return Observation(
        player_id=0,
        board=BoardSpec.standard(),
        rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 0, 0, 1, has_rolled=True),
        players=tuple(PublicPlayer(seat, 0, count, 0) for seat, count in enumerate((2, 1, 1, 0))),
        hand=(1, 0, 1, 0, 0),
        development=ZERO,
        buildings=(),
        roads=(),
        robber_tile=0,
        legal_actions=(Action("END_TURN"),),
        bank=(18, 18, 18, 19, 18),
        development_cards_remaining=25,
    )


def test_v13_declines_verified_incoming_offer_when_inventory_is_inconsistent(tmp_path):
    offer = TradeOffer(
        offer_id="new-offer", proposer=1, recipient=0, give=(1, 0, 0, 0, 0), receive=(0, 0, 1, 0, 0),
    )
    reject = Action("REJECT_TRADE", offer_id=offer.offer_id)
    accept = Action("ACCEPT_TRADE", offer_id=offer.offer_id)
    view = replace(
        _view(),
        bank=(18, 17, 18, 19, 19),
        context=DecisionContext("TRADE_RESPONSE", 0, 1, 7, has_rolled=True, offer=offer),
        legal_actions=(reject, accept),
    )
    policy = LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None), None, tmp_path, None, None)
    events = []
    policy.replay_audit = lambda kind, fields: events.append((kind, fields))
    assert policy.reply_to_offer(view, allow_counter=True) == reject
    assert events[0][0] == "incoming_trade_inventory_conflict"
    assert events[0][1]["offer_id"] == offer.offer_id
    assert policy.sequence == 0


@pytest.mark.parametrize(("native_payment", "native_request", "give", "receive", "retry"), [
    ({"lumber": 2}, {"ore": 1}, (2, 0, 0, 0, 0), (0, 0, 0, 0, 1), None),
    ({"lumber": 2}, {"brick": 1, "ore": 1}, (2, 0, 0, 0, 0), (0, 1, 0, 0, 1),
     QuoteRequest((1, 2), (1, 0, 0, 0, 0), (0, 0, 0, 0, 1))),
    ({"lumber": 3, "wool": 1}, {"ore": 1}, (2, 0, 0, 0, 0), (0, 0, 0, 0, 1), None),
    ({"lumber": 3}, {"brick": 1, "ore": 2}, (2, 0, 0, 0, 0), (0, 0, 0, 0, 2),
     QuoteRequest((1, 2), (1, 0, 0, 0, 0), (0, 0, 0, 0, 1))),
])
def test_live_v13_posts_small_trade_offers(native_payment, native_request, give, receive, retry):
    view = _view()
    view = replace(view, hand=(3, 1, 1, 0, 0), context=replace(view.context, eligible_partners=(1, 2)))
    policy = LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None), None, None, None, None)
    policy._menu = lambda _: [["end_turn"]]
    policy._request = lambda *args, **kwargs: [
        "offer", {"to": [1, 2, 3], "give": native_payment, "get": native_request},
    ]

    assert policy.propose_quote(view, TurnHistory(2)) == QuoteRequest((1, 2), give, receive)
    attempted = frozenset((seat, give, receive) for seat in (1, 2))
    assert policy.propose_quote(view, TurnHistory(1, attempted=attempted)) == retry


@pytest.mark.parametrize("is_attempted", [False, True])
def test_exact_trade_offer_uses_native_terms_and_visible_history(is_attempted):
    view = _view()
    view = replace(
        view, hand=(2, 0, 1, 0, 0), bank=(17, 18, 18, 19, 18),
        players=(replace(view.players[0], resource_count=3), *view.players[1:]),
        context=replace(view.context, eligible_partners=(1, 2)),
    )
    requests = []
    policy = LiveV13(
        0, SimpleNamespace(upstream_driver=lambda _: None, DECIDE_MS=1000),
        None, None, None, None, exact_offers=True,
    )
    policy.seats = {0: 0, 1: 2, 2: 3, 3: 1}
    policy.worker = SimpleNamespace(
        send=requests.append,
        receive=lambda _: {
            "type": "decide", "game_id": policy.game_id, "n": 0,
            "action": ["offer", {"to": [2, 3], "give": {"lumber": 2}, "get": {"brick": 1, "ore": 1}}],
        },
    )
    policy.worker_ready = True
    give = (2, 0, 0, 0, 0)
    receive = (0, 1, 0, 0, 1)
    attempted = frozenset({(1, give, receive)}) if is_attempted else frozenset()
    quote = policy.propose_quote(view, TurnHistory(2, attempted=attempted))

    assert requests[0]["trades"]["offer"] == {
        "to": [2, 3], "left": 2, "compare_builds": True, "exact_two_card_terms": True,
        "attempted": [
            ["offer", {"to": [2], "give": {"lumber": 2}, "get": {"brick": 1, "ore": 1}}],
        ] if is_attempted else [],
    }
    assert quote == (None if is_attempted else QuoteRequest((1, 2), give, receive))


def test_v13_keeps_prepared_trade_only_for_matching_position_and_attempts():
    policy = LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None), None, None, None, None)
    view = _view()
    future = Future()
    quote = QuoteRequest((1,), (1, 0, 0, 0, 0), (0, 0, 0, 0, 1))
    history = TurnHistory(2)
    policy.trade_searches.append((policy._trade_search_key(view, {}), history, future))
    assert policy._prepared_trade(view, history) is None
    future.set_result((quote, None))

    confirmed = replace(view, context=replace(view.context, version=19))
    assert policy.propose_quote(confirmed, history) == quote
    assert policy._prepared_trade(replace(confirmed, hand=(0, 0, 1, 0, 1)), history) is None
    assert policy._prepared_trade(confirmed, TurnHistory(1)) is None
    assert policy._prepared_trade(replace(confirmed, legal_actions=()), history) is None
    policy.hand_memory.floors[1] = (0, 0, 0, 0, 1)
    assert policy._prepared_trade(confirmed, history) is None


@pytest.mark.parametrize("everyone_declines", [False, True])
def test_live_market_waits_eight_seconds_unless_everyone_declines(monkeypatch, everyone_declines):
    now = 100.0
    monkeypatch.setattr(canvas_market, "monotonic", lambda: now)
    view = _view()
    terms = QuoteRequest((1, 2), (1, 0, 0, 0, 0), (0, 1, 0, 0, 0))
    action = Action("OFFER_TRADE", give=terms.give, receive=terms.receive)
    ids = {"red": 0, "blue": 1, "green": 2}
    row = CanvasOffer("red", terms.give, terms.receive, (), row_id="row-1")
    ledger = SimpleNamespace(
        players=tuple(CanvasPlayer(color, seat == 0, 0, 2, 0, 0, 0, name=color)
                      for color, seat in ids.items()),
        feed=normalize_snapshot(()),
        offers=(),
    )
    planned = []
    market = CanvasMarket(SimpleNamespace(
        start_trade_followup=lambda view, history, *, offer=None: planned.append((view, history, offer)),
    ))
    market.proposal = terms
    market.posted(replace(view, legal_actions=(*view.legal_actions, action)), action, row, feed=ledger.feed)
    assert [(v.hand, h.remaining, o) for v, h, o in planned] == [(view.hand, 2, None)]
    assert action not in planned[0][0].legal_actions
    assert not market.withdrawable()

    ledger.offers = (replace(row, willing=(("blue", (1, 2)),)),)
    assert market.select_live_deal(view, ledger, ids) is None
    assert [(v.hand, h.remaining, o.recipient) for v, h, o in planned[1:]] == [
        ((0, 1, 1, 0, 0), 2, 1),
    ]
    if not everyone_declines:
        now = 107.9
        assert not market.withdrawable()
        now = 108.0
        assert market.withdrawable()
        return

    now = 102.0
    ledger.offers = (replace(row, responses=(("blue", "rejected"), ("green", "rejected"))),)
    assert market.select_live_deal(view, ledger, ids) is None
    assert market.withdrawable()
    assert market.history.history_for(view).declined == frozenset(
        (seat, terms.give, terms.receive) for seat in terms.audience
    )


def test_open_seat_classic_geometry_and_port_wire_keys():
    view = _view()
    board = OpenSeatBoard(view.board)
    encoded = board.wire(view.robber_tile)
    assert len(encoded["tiles"]) == 37
    assert len({tuple(map(tuple, vertex)) for vertex in board.vertices}) == 54
    assert len(board.paths) == 72
    assert len(encoded["harbors"]) == 9
    for harbor in encoded["harbors"]:
        shared = set(map(tuple, harbor["path"][0])) & set(map(tuple, harbor["path"][1]))
        assert len(shared) == 2
        assert sorted(max(abs(q), abs(r), abs(q + r)) for q, r in shared) == [2, 3]
    assert board.move(Action("MOVE_ROBBER", target=0, partner=2))[1] == {
        "hex": encoded["robber"], "victim": 2,
    }
    assert board.move(Action("PLAY_YEAR_OF_PLENTY", resource="WHEAT")) == [
        "play_year_of_plenty", ["grain"],
    ]


def test_open_seat_hypotheses_conserve_cards_and_respect_visible_trade_funding():
    view = _view()
    required = {1: (0, 1, 0, 0, 0)}
    sample = public_hand_sample(view, required, Random(4))
    assert sample == (view.hand, required[1], (0, 0, 0, 0, 1), ZERO)
    state = open_seat_state(view, OpenSeatBoard(view.board), seed=4, required=required)
    assert state["players"][0]["hand_size"] == 2
    assert state["players"][1]["hand"]["brick"] == 1
    with pytest.raises(PerceptionError, match="public card counts"):
        public_hand_sample(view, {1: (0, 2, 0, 0, 0)}, Random(4))
    assert len(discard_menu((2, 2, 0, 1, 0), 2)) == 5


def test_open_seat_excludes_publicly_spent_non_knights_from_rival_hands():
    view = _view()
    players = (view.players[0], replace(view.players[1], development_count=3), *view.players[2:])
    view = replace(
        view, players=players, development_cards_remaining=20,
        events=(VisibleEvent(1, "PLAY_ROAD_BUILDING", actor=1),
                VisibleEvent(2, "PLAY_ROAD_BUILDING", actor=2)),
    )
    state = open_seat_state(view, OpenSeatBoard(view.board), seed=4)
    assert all(player["development"]["road_building"] == 0 for player in state["players"])
    assert [p["played"].get("road_building", 0) for p in state["players"]] == [0, 1, 1, 0]


def test_native_opening_seat_follows_prior_visible_placements():
    view = replace(
        _view(), context=DecisionContext("BUILD_INITIAL_SETTLEMENT", 0, 0, 0),
        buildings=(Building(0, 1), Building(7, 2), Building(19, 3)),
        events=(VisibleEvent(1, "PLAY_ROAD_BUILDING", actor=2),),
    )
    policy = object.__new__(LiveV13)
    policy.seat = 0
    policy.seats = None
    ordered = policy._ordered_view(view)
    assert ordered.player_id == ordered.context.actor == 3
    assert tuple(piece.owner for piece in ordered.buildings) == (0, 1, 2)
    assert ordered.events[0].actor == 1


def test_knight_ages_across_a_feed_gap_and_v13_logs_passing_on_it():
    view = _view()
    memory = DevelopmentTurn()
    drawn = replace(
        view,
        development=(1, 0, 0, 0, 0),
        development_cards_remaining=24,
        players=(replace(view.players[0], development_count=1), *view.players[1:]),
    )
    ledger = SimpleNamespace(
        prompt="Your Turn", card_dialog=None, discard=None, composer=None, card_tools=((0, (20, 40)),),
    )
    memory.bought(view, drawn)
    assert memory.menu(drawn, ledger) == ()

    # The browser shows an opponent's turn even though the chat feed has no roll.
    memory.advance(replace(drawn, context=replace(drawn.context, actor=1, turn_owner=1, version=2)))
    next_turn = replace(drawn, context=replace(drawn.context, version=3, turn_number=4, has_rolled=False))
    ledger.prompt = "Roll Dice"
    knight = Action("PLAY_KNIGHT_CARD")
    controls = memory.menu(next_turn, ledger)
    assert controls == ((knight, (20, 40)),)
    next_turn = replace(next_turn, legal_actions=(Action("ROLL"), *(action for action, _ in controls)))

    audit = []
    requests = []
    policy = LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None, DECIDE_MS=1000), None, None, None, None)
    policy.worker = SimpleNamespace(
        send=requests.append,
        receive=lambda _: {"type": "decide", "game_id": policy.game_id, "n": 0, "action": ["roll"]},
    )
    policy.worker_ready = True
    policy.decision_audit = lambda status, fields: audit.append((status, fields))

    assert policy.act(policy_observation(next_turn)) == Action("ROLL")
    assert requests[0]["legal"] == [["roll"], ["play_knight"]]
    assert [status for status, _ in audit] == ["native_menu", "native_selected"]
    assert audit[0][1]["native_actions"] == requests[0]["legal"]
    assert audit[1][1]["selected"] == ["roll"]


def test_closed_feed_offer_constrains_a_later_compact256_request():
    view = replace(_view(), legal_actions=(Action("END_TURN"), Action("BUY_DEVELOPMENT_CARD")))
    requests = []
    policy = LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None, DECIDE_MS=1000), None, None, None, None)
    policy.seats = {0: 0, 1: 2, 2: 1, 3: 3}
    policy.worker = SimpleNamespace(
        send=requests.append,
        receive=lambda _: {"type": "decide", "game_id": policy.game_id, "n": 0, "action": ["end_turn"]},
    )
    policy.worker_ready = True
    ids = {"red": 0, "blue": 1, "green": 2, "orange": 3}
    players = tuple(CanvasPlayer(color, seat == 0, 0, 0, 0, 0, 0, name)
                    for (color, seat), name in zip(ids.items(), ("Guest", "Blue", "Green", "Orange"), strict=True))
    receipts = CanvasReceipts()
    roll = {"tokens": [{"kind": "text", "text": "Blue rolled "},
                       {"kind": "icon", "alt": "dice_1"}, {"kind": "icon", "alt": "dice_2"}]}
    post = {"tokens": [{"kind": "text", "text": "Blue wants to give "},
                       {"kind": "icon", "alt": "Brick"}, {"kind": "text", "text": " for "},
                       {"kind": "icon", "alt": "Ore"}]}
    for rows in ([roll], [roll, post], [roll, post]):
        ledger = SimpleNamespace(feed=normalize_snapshot(rows), players=players)
        receipts.updated(ledger, ids, view.context.version)
        policy.observe_hand_evidence(view, receipts.hand_events, (), ids, continuous=receipts.hand_continuous)

    assert policy.act(view) == Action("END_TURN")
    sampled_blue = next(player for player in requests[0]["state"]["players"] if player["seat"] == 2)
    assert sampled_blue["hand"]["brick"] == 1
    assert sampled_blue["hand"]["ore"] == 0


def test_buyer_review_samples_with_both_remembered_and_current_funding():
    view = _view()
    brick, ore = (0, 1, 0, 0, 0), (0, 0, 0, 0, 1)
    wood = (1, 0, 0, 0, 0)
    policy = LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None), None, None, None, None)
    policy.hand_memory.floors = {1: brick}
    policy._request = lambda *_args, **_kwargs: ["cancel"]
    route = Quote("offer", 1, 1, 0, (2,), wood, ore)
    counter = TradeOffer("counter", 2, 0, ore, wood)

    def review(view, quote, willing, counters, native, required):
        sample = public_hand_sample(view, required, Random(4))
        assert sample[1] == brick
        assert sample[2] == ore
        return native, "kept"

    policy.review = review
    assert policy.choose_visible_deal(view, route, (), (counter,)) is None
    assert policy.buyer_reviews["kept"] == 1


@pytest.mark.parametrize("revised", [False, True])
def test_buyer_logs_visible_menu_and_withdraws_on_conflicting_inventory(revised):
    view = _view()
    wood, ore = (1, 0, 0, 0, 0), (0, 0, 0, 0, 1)
    policy = LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None), None, None, None, None)
    route = Quote("offer", 1, 1, 0, (2,), wood, ore)
    counter = TradeOffer("counter", 2, 0, ore, (2, 0, 0, 0, 0))
    audit = []
    policy.replay_audit = lambda status, fields: audit.append((status, fields))

    def conflict(*args, **kwargs):
        raise v13_live.OpenSeatInventoryError("conflicting stock")

    policy._request = conflict
    assert policy.choose_visible_deal(view, route, () if revised else (2,), (counter,) if revised else ()) is None
    assert [status for status, _ in audit] == ["buyer_menu", "buyer_inventory_conflict"]
    assert audit[0][1]["review_eligible"] is revised
    assert audit[1][1]["reason"] == "conflicting stock"
    assert not policy.buyer_reviews


def test_hand_memory_weakens_on_hidden_losses_and_does_not_reapply_a_stale_row():
    memory = OpponentHandMemory()
    view = _view()
    ids = {"blue": 1}
    brick = (0, 2, 0, 0, 0)
    ore = (0, 0, 0, 0, 1)
    view = replace(view, players=tuple(
        replace(player, resource_count=3) if player.player_id == 1 else player for player in view.players
    ))
    offer = CanvasOffer("blue", brick, ore, (), row_id="offer")
    memory.observe(view, (), (offer,), ids, continuous=False)
    assert memory.floors == {1: brick}

    after_discard = replace(view, players=tuple(
        replace(player, resource_count=2) if player.player_id == 1 else player for player in view.players
    ))
    discard = VisibleEvent(2, "HAND_HIDDEN_DISCARD", actor=1, count=1)
    memory.observe(after_discard, (discard,), (offer,), ids, continuous=True)
    assert memory.floors == {1: (0, 1, 0, 0, 0)}

    settled = VisibleEvent(3, "DOMESTIC_TRADE", actor=1, recipient=2, give=(0, 1, 0, 0, 0), receive=ore)
    memory.observe(after_discard, (settled,), (), ids, continuous=True)
    assert memory.floors[1] == ore
    memory.observe(after_discard, (), (offer,), ids, continuous=True)
    assert memory.floors[1] == ore
    memory.observe(after_discard, (), (), ids, continuous=False)
    assert memory.floors == {}


def test_current_funding_takes_precedence_when_remembered_cards_conflict_with_bank():
    policy = LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None), None, None, None, None)
    brick = (0, 1, 0, 0, 0)
    policy.hand_memory.floors = {1: brick}
    assert policy._required_hands(_view(), {})[1] == brick
    assert policy._required_hands(_view(), {2: brick}) == {2: brick}


def test_finished_turn_quote_does_not_block_a_new_players_offer_with_the_same_row_id():
    view = _view()
    terms = QuoteRequest((1,), (1, 0, 0, 0, 0), (0, 1, 0, 0, 0))
    action = Action("OFFER_TRADE", give=terms.give, receive=terms.receive)
    row = SimpleNamespace(row_id="row-1", proposer="red", exact=True, give=terms.give, receive=terms.receive)
    ledger = SimpleNamespace(composer=None, offers=(row,))
    ids = {"red": 0, "blue": 1}
    market = CanvasMarket(None)
    market.proposal = terms
    market.posted(view, action, row, feed=None)

    market.clear_ended_turn_quote(view, ledger, ids)
    assert market.outstanding is not None
    next_turn = replace(view, context=replace(view.context, turn_owner=1, turn_number=1))
    market.clear_ended_turn_quote(next_turn, ledger, ids)
    assert market.outstanding is not None

    ledger.offers = (SimpleNamespace(row_id=row.row_id, proposer="blue"),)
    market.clear_ended_turn_quote(next_turn, ledger, ids)
    assert market.outstanding is None


def test_close_to_turn_deadline_skips_an_optional_player_offer():
    view = _view()
    view = replace(view, context=replace(view.context, eligible_partners=(1,)))
    terms = QuoteRequest((1,), (1, 0, 0, 0, 0), (0, 1, 0, 0, 0))
    market = CanvasMarket(SimpleNamespace(propose_quote=lambda *_: terms))
    ledger = SimpleNamespace(
        prompt="Your Turn", turn_seconds=8, composer=None, offers=(),
        toolbar=(SimpleNamespace(asset="icon_trade", point=(10, 20)),),
    )

    assert market.offer_action(view, ledger) is None
    ledger.turn_seconds = 30
    assert market.offer_action(view, ledger) == Action("OFFER_TRADE", give=terms.give, receive=terms.receive)


def test_guest_discard_survives_other_players_finishing_their_discards():
    view = _view()
    hand = (0, 2, 2, 5, 2)
    roll = VisibleEvent(91, "DICE_ROLL", actor=0, count=7)
    view = replace(
        view, hand=hand, events=(roll,),
        context=DecisionContext("DISCARD", 0, 0, 92, turn_number=37, discard_remaining=5),
        players=tuple(PublicPlayer(seat, 0, count, 0) for seat, count in enumerate((11, 7, 7, 8))),
        bank=(17, 13, 10, 7, 15),
    )
    calls = []
    action = Action("DISCARD_BATCH", give=(0, 0, 0, 5, 0))

    class Policy:
        def discard(self, observation):
            calls.append(observation)
            return action

    market = CanvasMarket(Policy())
    assert market.discard(view) == action
    later = replace(
        view, context=replace(view.context, version=93),
        players=(*view.players[:3], replace(view.players[3], resource_count=4)),
        bank=(17, 13, 14, 7, 15),
    )
    assert market.discard(later) == action
    assert calls == [view]
    next_roll = replace(
        later, events=(*later.events, replace(roll, sequence=110)),
        context=replace(later.context, version=111, turn_number=41),
    )
    assert market.discard(next_roll) == action
    assert calls == [view, next_roll]


def test_scored_buyer_accepts_hidden_bank_with_legacy_evaluator(monkeypatch):
    from catan_bot import contracts, dynamic_market
    from catan_bot.adapters.observation_io import view_from_dict

    checked = []

    def read(payload):
        assert "bank_lower_bound" not in payload["observation"]
        checked.append(view_from_dict(payload))
        return checked[-1]

    class UnsupportedProjection(Exception):
        pass

    def project(*args):
        raise UnsupportedProjection

    identity = {"manifest_sha256": "release", "checkpoint_sha256": "weights"}
    modules = {
        "contracts": contracts,
        "dynamic_market": dynamic_market,
        "native_singleton_buyer": SimpleNamespace(
            SERVICE_ID=identity, VALUE_GPTQ="value", native_trade_identity=lambda **_: identity,
        ),
        "native_counter_price": SimpleNamespace(
            _UNCHANGED=(), _ordinary_menu=project, UnsupportedProjection=UnsupportedProjection,
        ),
        "observation_io": SimpleNamespace(view_from_dict=read),
    }
    monkeypatch.setattr(v13_live, "import_module", lambda name: modules[name.split(".")[-1]])
    review, _ = v13_live._released_review("release")
    view = replace(_view(), bank_lower_bound=(14, 14, 14, 14, 14))
    wood, ore, sheep = (1, 0, 0, 0, 0), (0, 0, 0, 0, 1), (0, 0, 1, 0, 0)
    quote = Quote("offer", 1, 1, 0, (2,), wood, ore)
    counter = TradeOffer("counter", 2, 0, ore, sheep)
    assert review(view, quote, (), (counter,), counter, {2: ore}) == (counter, "unsupported_menu")
    assert checked == [replace(view, bank_lower_bound=None)]
    assert view.bank_lower_bound == (14,) * 5
