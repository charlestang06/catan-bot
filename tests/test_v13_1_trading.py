"""Replay the public trade inputs without retaining any player-identifying data."""

from dataclasses import replace

from catan_bot.board import BoardSpec, Port, RulesConfig
from catan_bot.contracts import (
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    ResourceBelief,
    Road,
)
from catan_bot.dynamic_market import QuoteRequest, TurnHistory
from catan_bot.v13_1.trading import gives_rival_win, select_quote

WOOD = (1, 0, 0, 0, 0)
WHEAT = (0, 0, 0, 1, 0)
TWO_ORE = (0, 0, 0, 0, 2)
TWO_SHEEP = (0, 0, 2, 0, 0)
ALL = (1, 2, 3)


def _replay(version, hand, points, counts, buildings, roads, terrain, rolls, robber):
    tiles = BoardSpec.standard().tiles
    board = BoardSpec.from_hexes([(t.q, t.r) for t in tiles], terrain.split(), rolls)
    return Observation(
        player_id=0,
        board=board,
        rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 0, 0, version, has_rolled=True, eligible_partners=ALL),
        players=tuple(PublicPlayer(i, points[i], counts[i], 0) for i in range(4)),
        hand=hand,
        development=ZERO,
        buildings=tuple(Building(*b) for b in buildings),
        roads=tuple(Road(*r) for r in roads),
        robber_tile=robber,
        legal_actions=(Action("END_TURN"), Action("BUY_DEVELOPMENT_CARD")),
    )


def _fort():
    return _replay(
        82,
        (0, 0, 2, 2, 1),
        (2, 2, 2, 3),
        (5, 6, 10, 2),
        [(2, 3), (6, 3), (8, 2), (20, 0), (25, 0), (29, 3), (34, 1), (42, 1), (44, 2)],
        [
            (1, 3),
            (7, 2),
            (10, 3),
            (13, 0),
            (24, 0),
            (31, 0),
            (41, 3),
            (56, 1),
            (62, 1),
            (63, 1),
            (66, 2),
        ],
        "ORE WOOD WHEAT DESERT WHEAT SHEEP WOOD WHEAT BRICK SHEEP SHEEP BRICK WHEAT WOOD ORE ORE WOOD SHEEP BRICK",
        [3, 8, 10, 0, 4, 5, 9, 6, 9, 11, 6, 12, 2, 10, 3, 11, 5, 8, 4],
        8,
    )


def test_fort6648_82_keeps_wheat_for_immediate_city():
    log = []
    choice = select_quote(
        _fort(),
        TurnHistory(3),
        QuoteRequest(ALL, WHEAT, TWO_ORE),
        audit=lambda kind, row: log.append((kind, row)),
    )
    assert choice == QuoteRequest(ALL, TWO_SHEEP, TWO_ORE)
    assert log[0][0] == "v13_1_offer"
    assert log[0][1]["ranked"][0]["unlocks"] == ["BUILD_CITY"]


def test_crop1770_87_one_for_one_still_unlocks_settlement():
    view = _replay(
        87,
        (0, 1, 1, 3, 1),
        (2, 3, 2, 2),
        (6, 4, 3, 6),
        [(3, 1), (13, 0), (16, 2), (18, 3), (24, 0), (25, 3), (32, 1), (34, 1), (38, 2)],
        [(3, 1), (7, 0), (14, 0), (26, 3), (31, 3), (35, 2), (40, 1), (42, 0), (44, 1), (50, 2)],
        "BRICK BRICK WHEAT SHEEP SHEEP BRICK WOOD ORE WOOD WHEAT ORE WHEAT WHEAT ORE WOOD DESERT SHEEP WOOD SHEEP",
        [6, 2, 5, 3, 9, 10, 8, 8, 4, 11, 3, 4, 10, 5, 6, 0, 9, 12, 11],
        4,
    )
    native = QuoteRequest(ALL, WHEAT, (1, 0, 1, 0, 0))
    assert select_quote(view, TurnHistory(3), native) == QuoteRequest(ALL, WHEAT, WOOD)


def test_never_reposts_or_broadens_an_invitation():
    native = QuoteRequest((2,), WHEAT, TWO_ORE)
    blocked = TurnHistory(1, attempted=frozenset({(2, TWO_SHEEP, TWO_ORE)}))
    selected = select_quote(_fort(), blocked, native)
    assert selected.audience == (2,)
    assert (2, selected.give, selected.receive) not in blocked.attempted
    assert select_quote(_fort(), TurnHistory(0), native) is None
    assert select_quote(_fort(), TurnHistory(2), None) is None
    assert select_quote(_fort(), TurnHistory(2), replace(native, audience=(0,))) is None


def test_no_seller_can_supply_two_ore_or_port_matches_price():
    view = _fort()
    native = QuoteRequest((1,), TWO_SHEEP, TWO_ORE)
    rival = replace(view.players[1], resource_count=1)
    assert (
        select_quote(
            replace(view, players=(view.players[0], rival, *view.players[2:])),
            TurnHistory(3),
            native,
        )
        is None
    )
    view = replace(
        view,
        hand=(0, 0, 2, 2, 2),
        legal_actions=(Action("MARITIME_TRADE", give=TWO_SHEEP, receive=(0, 0, 0, 0, 1)),),
    )
    # Block the cheaper alternative. The same bank payment needs no invitation.
    blocked = TurnHistory(1, declined=frozenset({(1, (0, 0, 1, 0, 0), (0, 0, 0, 0, 1))}))
    ask = replace(native, receive=(0, 0, 0, 0, 1))
    # Eighteen rivals' cards can include all seventeen remaining ore.
    # The estimated bank and a projected button cannot prove availability.
    estimated = replace(view, bank=(15, 15, 14, 14, 13), bank_lower_bound=ZERO)
    assert select_quote(estimated, blocked, ask) == ask
    assert select_quote(replace(estimated, bank_lower_bound=ask.receive), blocked, ask) is None
    # With only sixteen rival cards at least one ore must be in the bank.
    few = replace(view.players[2], resource_count=8)
    guaranteed = replace(estimated, players=(*view.players[:2], few, view.players[3]))
    assert select_quote(guaranteed, blocked, ask) is None


def test_known_seller_city_finish_is_avoided_unless_we_score_first():
    view = _fort()
    # Opponent can pay sheep and would receive the final ore for their city.
    hand = (0, 0, 1, 2, 2)
    exact = ResourceBelief(1, hand, hand, hand, ZERO, exact=True)
    rival = replace(view.players[1], resource_count=5, victory_points=9)
    view = replace(
        view,
        hand=(0, 0, 0, 2, 1),
        beliefs=(exact,),
        players=(view.players[0], rival, *view.players[2:]),
    )
    native = QuoteRequest((1,), (0, 0, 0, 0, 1), (0, 0, 1, 0, 0))
    # An alternative paid in wheat would fund development without gifting the city.
    assert select_quote(view, TurnHistory(3), native) == replace(native, give=WHEAT)
    own = replace(view.players[0], victory_points=9)
    view = replace(view, players=(own, *view.players[1:]), hand=(1, 1, 0, 1, 1))
    assert select_quote(view, TurnHistory(3), native) == native


def test_immediate_winning_build_preempts_invitation():
    view = _fort()
    view = replace(
        view,
        players=(replace(view.players[0], victory_points=9), *view.players[1:]),
        hand=(0, 0, 2, 2, 3),
        legal_actions=(Action("BUILD_CITY", target=20),),
    )
    assert select_quote(view, TurnHistory(3), QuoteRequest(ALL, TWO_SHEEP, TWO_ORE)) is None


def test_does_not_spend_an_invitation_on_a_speculative_one_for_two():
    view = replace(_fort(), hand=(0, 0, 2, 1, 0))
    # fort6648, v283. Two wood alone cannot pay for anything from this hand.
    speculative = QuoteRequest(ALL, WHEAT, (2, 0, 0, 0, 0))
    assert select_quote(view, TurnHistory(3), speculative) is None


def test_funding_uses_guaranteed_stock_and_public_evidence_instead_of_estimates():
    view = _fort()
    # Only two ore remain outside the bank and this player's hand.
    stock = (0, 0, 0, 0, 16)
    view = replace(view, bank=(0, 0, 0, 0, 18), bank_lower_bound=stock)
    native = QuoteRequest((1,), TWO_SHEEP, TWO_ORE)
    # Prevent the alternate settlement ask at this position.
    view = replace(view, roads=())
    assert select_quote(view, TurnHistory(3), native) == native
    # A different seat is demonstrably holding one of those two ore.
    assert select_quote(view, TurnHistory(3), native, floors={2: (0, 0, 0, 0, 1)}) is None
    # Or the seller has already accounted for five of their six cards.
    assert select_quote(view, TurnHistory(3), native, floors={1: (0, 0, 5, 0, 0)}) is None


def test_rival_finish_requires_visible_evidence_and_an_available_city():
    view = _fort()
    rival = replace(view.players[1], victory_points=9)
    view = replace(view, players=(view.players[0], rival, *view.players[2:]))
    ore = (0, 0, 0, 0, 1)
    sheep = (0, 0, 1, 0, 0)
    floors = {1: (0, 0, 0, 2, 2)}
    assert not gives_rival_win(view, 1, ore, sheep)
    assert gives_rival_win(view, 1, ore, sheep, floors=floors)
    assert not gives_rival_win(view, 1, ore, WHEAT, floors=floors)
    no_city = replace(
        view, players=(view.players[0], replace(rival, cities_left=0), *view.players[2:])
    )
    assert not gives_rival_win(no_city, 1, ore, sheep, floors=floors)
    no_pieces = replace(view, buildings=tuple(b for b in view.buildings if b.owner != 1))
    assert not gives_rival_win(no_pieces, 1, ore, sheep, floors=floors)


def test_finish_first_exception_depends_on_whose_turn_it_is():
    view = _fort()
    own, rival = [replace(p, victory_points=9) for p in view.players[:2]]
    view = replace(view, players=(own, rival, *view.players[2:]), hand=(1, 1, 0, 1, 1))
    ore = (0, 0, 0, 0, 1)
    sheep = (0, 0, 1, 0, 0)
    floors = {1: (0, 0, 0, 2, 2)}
    assert not gives_rival_win(view, 1, ore, sheep, floors=floors)
    incoming = replace(view, context=replace(view.context, kind="TRADE_RESPONSE", turn_owner=1))
    assert gives_rival_win(incoming, 1, ore, sheep, floors=floors)


def test_sheep2923_179_barter_for_contested_site_only_with_time_and_surplus():
    view = _replay(
        179,
        (4, 0, 3, 3, 0),
        (4, 3, 4, 4),
        (10, 4, 5, 6),
        [
            (13, 2, 2),
            (14, 3),
            (18, 1, 2),
            (25, 1),
            (29, 3),
            (34, 2),
            (38, 0, 2),
            (41, 0, 2),
            (47, 3, 2),
            (50, 2),
        ],
        [
            (9, 1),
            (13, 2),
            (21, 1),
            (23, 3),
            (32, 1),
            (36, 3),
            (50, 0),
            (56, 2),
            (57, 2),
            (58, 0),
            (62, 3),
            (66, 2),
        ],
        "WHEAT BRICK WOOD SHEEP WHEAT ORE WHEAT WOOD BRICK SHEEP SHEEP DESERT WOOD WHEAT SHEEP BRICK WOOD ORE ORE",
        [12, 11, 4, 9, 6, 3, 8, 10, 5, 11, 10, 0, 8, 4, 9, 5, 3, 6, 2],
        0,
    )
    view = replace(
        view,
        board=replace(view.board, ports=(Port((26, 40)),)),
        legal_actions=(Action("END_TURN"),),
    )
    native = QuoteRequest(ALL, (1, 0, 0, 1, 0), (0, 0, 0, 0, 1))
    brick = (0, 1, 0, 0, 0)
    # In the replay seat 1 was a road away and held only four cards.
    # The payment for that road must be counted as well as the settlement.
    assert select_quote(view, TurnHistory(2), native).receive != brick
    ready_rival = replace(view.players[1], resource_count=6)
    view = replace(view, players=(view.players[0], ready_rival, *view.players[2:]))
    audit = []
    candidate = select_quote(view, TurnHistory(2), native, audit=lambda _, row: audit.append(row))
    assert candidate.receive == brick and sum(candidate.give) == 1
    assert audit[0]["ranked"][0]["contested_site"] == 40
    # If the first exchange succeeds, one remaining invitation can complete
    # the resource set for both the approach road and the settlement.
    hand = tuple(h - g + r for h, g, r in zip(view.hand, candidate.give, brick, strict=True))
    second = select_quote(replace(view, hand=hand), TurnHistory(1), native)
    assert second.receive == brick and sum(second.give) == 1
    assert all(
        h - g + r >= needed
        for h, g, r, needed in zip(hand, second.give, brick, (2, 2, 1, 1, 0), strict=True)
    )
    # Two missing bricks and one invitation cannot complete the route.
    assert select_quote(view, TurnHistory(1), native).receive != brick
    # No public rival approach, no wool, or a lack of brick all cancel the race.
    alone = replace(view, roads=tuple(r for r in view.roads if r.owner != 1))
    no_wool = replace(view, hand=(4, 0, 0, 3, 0))
    low_supply = replace(view, bank_lower_bound=(0, 18, 0, 0, 0))
    for changed in (alone, no_wool, low_supply):
        assert select_quote(changed, TurnHistory(3), native).receive != brick


def test_keep_a_funded_native_city_price_on_close_call_then_reprice():
    view = replace(_fort(), hand=(0, 0, 2, 2, 2), roads=())
    ore = (0, 0, 0, 0, 1)
    native = QuoteRequest((1,), TWO_SHEEP, ore)
    assert select_quote(view, TurnHistory(3), native) == native
    prior = TurnHistory(2, attempted=frozenset({(1, TWO_SHEEP, ore)}))
    assert select_quote(view, prior, native) == replace(native, give=(0, 0, 1, 0, 0))
