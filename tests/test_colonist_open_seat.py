from dataclasses import replace
from random import Random
from types import SimpleNamespace

import pytest

from catan_bot.adapters.colonist import v13_live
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
from catan_bot.dynamic_market import Quote, QuoteRequest


@pytest.mark.parametrize("error", [FileNotFoundError("scorer graph"), ValueError("scorer checksum")])
def test_v13_uses_native_trade_when_scorer_is_missing(monkeypatch, error):
    def singleton_identity():
        raise error

    def import_module(name):
        if name.endswith(".native_singleton_buyer"):
            return SimpleNamespace(singleton_identity=singleton_identity)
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
