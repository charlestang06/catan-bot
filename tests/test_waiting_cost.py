"""Rules-level examples for blind-card and exact-site prices, independent of arena results."""

import json
import subprocess
import sys
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.board import BoardSpec, Port, RulesConfig, Tile
from colonist_rl.contracts import (
    DEVELOPMENT_CARDS,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    ResourceBelief,
    Road,
    VisibleEvent,
)
from colonist_rl.planner.waiting_cost import (
    _line,
    _Path,
    _pay,
    _Position,
    _unseen,
    price_waiting_cost,
)

TARGET = 2


def test_optimized_interpreter_debits_the_first_purchase_and_returns_identical_quote():
    checkout = Path(__file__).resolve().parents[1]
    example = checkout / "docs/experiments/waiting-cost-pricer/site-49.json"
    normal = price_waiting_cost(view_from_dict(json.loads(example.read_bytes())), 49)
    output = subprocess.check_output(
        [
            sys.executable,
            "-O",
            "-m",
            "colonist_rl",
            "price-wait",
            "--observation",
            str(example),
            "--site",
            "49",
        ],
        cwd=checkout,
        text=True,
    )
    assert json.loads(output) == json.loads(json.dumps(asdict(normal)))


def position(*, tiles=(), ports=(), hand=(1, 1, 1, 1, 1), lengths=2):
    # A single route 0..9, a home city at 0, and an open site two roads out.
    terrain = (*tiles, (9, "DESERT", 0))
    board = BoardSpec(
        tuple(Tile(i, i, 0, kind, number) for i, (_, kind, number) in enumerate(terrain)),
        tuple((v, 0) for v in range(10)),
        tuple((v, v + 1) for v in range(9)),
        tuple((v,) for v, _, _ in terrain),
        tuple(() for _ in terrain),
        ports,
    )
    return Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 90, turn_number=37, has_rolled=True),
        (
            PublicPlayer(0, 2, sum(hand), 0, longest_road=lengths),
            *(PublicPlayer(n, 2, 0, 0) for n in range(1, 4)),
        ),
        hand,
        (0, 0, 0, 0, 0),
        (Building(0, 0, 2),),
        tuple(Road(e, 0) for e in range(lengths)),
        len(terrain) - 1,
        (Action("BUILD_SETTLEMENT", TARGET), Action("BUY_DEVELOPMENT_CARD"), Action("END_TURN")),
        bank=tuple(19 - n for n in hand),
    )


def test_blind_probabilities_subtract_known_faces_and_deduplicate_public_plays():
    view = position()
    plays = (
        VisibleEvent(20, "PLAY_MONOPOLY", 2, 0),
        VisibleEvent(20, "PLAY_MONOPOLY", 2, 1),
        VisibleEvent(21, "PLAY_KNIGHT_CARD", 0),
    )
    view = replace(
        view,
        events=plays,
        development=(1, 0, 0, 0, 1),
        players=(
            replace(view.players[0], played_knights=2, development_count=2),
            replace(view.players[1], played_knights=1, development_count=4),
            *view.players[2:],
        ),
    )
    expected = dict(zip(DEVELOPMENT_CARDS, (10 / 19, 2 / 19, 1 / 19, 2 / 19, 4 / 19), strict=True))
    assert _unseen(view) == expected
    quote = price_waiting_cost(view, TARGET)
    assert quote.draw_probabilities == expected
    assert quote.card_value == pytest.approx(
        sum(quote.card_type_values[face] * p for face, p in expected.items())
    )
    assert quote.margin == pytest.approx(quote.card_value - quote.settle_value)
    assert json.loads(json.dumps(asdict(quote)))["target"] == TARGET
    assert quote == price_waiting_cost(view, TARGET)


def test_no_quote_for_malformed_roster_hand_or_unavailable_menu():
    view = position()
    for altered in (
        replace(view, players=(replace(view.players[0], player_id=5), *view.players[1:])),
        replace(view, hand=(1, 1, 1, 1)),
        replace(view, development=(1, 1, 1, 1)),
        replace(view, hand=(1, 1, 1, 1, 0)),
        replace(view, robber_tile=-1),
        replace(view, legal_actions=view.legal_actions[1:]),
        replace(view, legal_actions=view.legal_actions[:1]),
        replace(view, context=replace(view.context, has_rolled=False)),
        replace(
            view,
            players=(
                view.players[0],
                replace(view.players[1], development_count=25),
                *view.players[2:],
            ),
        ),
    ):
        assert price_waiting_cost(altered, TARGET) is None
    assert price_waiting_cost(view, TARGET + 1) is None


def test_settlement_scores_a_persistent_point_and_blocks_ties():
    # Even when both purchases are already funded and can execute on this turn,
    # the card receives equal VP at all three checkpoints and no recommendation.
    view = position(hand=(1, 1, 2, 2, 1))
    quote = price_waiting_cost(view, TARGET)
    assert quote.margin == pytest.approx(0.0)
    assert quote.recovery_by_two == pytest.approx(1.0)
    assert not quote.buy_card
    almost_won = replace(
        view, players=(replace(view.players[0], victory_points=9), *view.players[1:])
    )
    quote = price_waiting_cost(almost_won, TARGET)
    assert quote.settle_value == pytest.approx(1.0)
    assert not quote.buy_card


def test_new_port_prices_an_achievable_trade_and_duplicate_access_has_zero_value():
    # After settling: three wood, one wheat, three ore. Trade two wood for the
    # missing wheat to upgrade the new settlement. Without the port, no upgrade.
    hand = (4, 1, 1, 2, 3)
    wood = Port((2, 3), "WOOD", 2)
    quote = price_waiting_cost(position(ports=(wood,), hand=hand), TARGET)
    assert quote.port_value == pytest.approx(1.0)
    assert quote.settle_value == pytest.approx(2.0)
    already_owned = position(hand=hand, ports=(Port((0, 1), "WOOD", 2), wood))
    assert price_waiting_cost(already_owned, TARGET).port_value == 0
    assert price_waiting_cost(position(ports=(wood,)), TARGET).port_value == 0


def test_bank_exhaustion_prevents_exchange_and_failed_recipe_preserves_hand():
    hand = [2, 0, 0, 1, 3]
    bank = [17, 19, 19, 0, 16]
    start = (hand.copy(), bank.copy())
    ratios = (2, 4, 4, 4, 4)
    cost = (0, 0, 0, 2, 3)
    assert not _pay(hand, bank, cost, ratios)
    assert (hand, bank) == start
    bank[3] = 1
    assert _pay(hand, bank, cost, ratios)
    assert hand == [0, 0, 0, 0, 0]
    assert bank == [19, 19, 19, 2, 19]


def test_robbed_site_does_not_generate_forgone_resources_and_settlement_starts_immediately():
    view = position(tiles=((2, "ORE", 6),))
    waiting = _Path(_Position(view, TARGET), "MONOPOLY", True)
    waiting.roll(6)
    assert waiting.lost == [0, 0, 0, 0, 1]
    settled = _Path(_Position(view, TARGET), None, False)
    settled.roll(6)
    assert settled.hand[-1] == view.hand[-1] + 1
    assert settled.earned_vp == 1
    robbed = _Path(_Position(replace(view, robber_tile=0), TARGET), "MONOPOLY", True)
    robbed.roll(6)
    assert robbed.lost == [0, 0, 0, 0, 0]


def test_new_knight_unblocks_own_roll_after_three_rival_rolls_and_uses_only_play_slot():
    view = position(tiles=((0, "WHEAT", 6),))
    view = replace(
        view,
        robber_tile=0,
        players=(
            replace(view.players[0], played_knights=2, development_count=1),
            *view.players[1:],
        ),
        development=(0, 1, 0, 0, 0),
    )
    path = _Path(_Position(view, TARGET), "KNIGHT", True)
    path.spend(0, 9, True)
    for _ in range(3):
        path.roll(6)
    assert not path.army_award and path.earned_vp == 0 and path.hand[3] == 0
    path.before_own_roll(1)
    path.roll(6)
    assert path.army_award and path.earned_vp == 2 and path.hand[3] == 2
    path.spend(1, 9, True)
    assert path.held["YEAR_OF_PLENTY"] == 1 and not path.site


def test_when_only_knights_remain_an_actual_largest_army_claim_can_justify_waiting():
    view = position()
    special = ("MONOPOLY", "YEAR_OF_PLENTY", "ROAD_BUILDING")
    events = tuple(
        VisibleEvent(2 * i + j, "PLAY_" + face, 1) for i, face in enumerate(special) for j in (0, 1)
    )
    view = replace(
        view,
        events=events,
        players=(
            replace(view.players[0], played_knights=2, development_count=5),
            *view.players[1:],
        ),
        development=(0, 0, 0, 0, 5),
    )
    quote = price_waiting_cost(view, TARGET)
    assert quote.draw_probabilities["KNIGHT"] == 1
    assert quote.card_value == pytest.approx(4 / 3)
    assert quote.settle_value == 1 and quote.buy_card and quote.recovery_by_two == 0
    incumbent = replace(view.players[1], played_knights=3, has_largest_army=True)
    denied = price_waiting_cost(
        replace(view, players=(view.players[0], incumbent, *view.players[2:])), TARGET
    )
    assert denied.card_value == 0 and not denied.buy_card


def test_road_building_scores_only_a_real_legal_trail_and_vp_counts_on_purchase():
    view = position(lengths=3)
    p = _Position(view, TARGET)
    assert _line(p, "ROAD_BUILDING", True)[0] == pytest.approx(4 / 3)
    assert _line(p, "VICTORY_POINT", True)[0] == 1
    blocked = replace(view, buildings=(*view.buildings, Building(4, 1)))
    assert _line(_Position(blocked, TARGET), "ROAD_BUILDING", True)[0] == 0


def test_plenty_and_monopoly_fund_real_recipes_and_rivals_can_secure_the_site_first():
    view = position()
    p = _Position(view, TARGET)
    assert _line(p, "YEAR_OF_PLENTY", True)[0] == pytest.approx(2 / 3)
    assert _line(p, "MONOPOLY", True)[0] == 0
    ample = position(hand=(1, 1, 2, 1, 1))
    rival_hand = (1, 1, 1, 1, 0)
    ample = replace(
        ample,
        players=(ample.players[0], replace(ample.players[1], resource_count=4), *ample.players[2:]),
        bank=tuple(19 - a - b for a, b in zip(ample.hand, rival_hand, strict=True)),
        beliefs=(ResourceBelief(1, rival_hand, rival_hand, rival_hand, (0,) * 5, exact=True),),
    )
    assert _line(_Position(ample, TARGET), "MONOPOLY", True)[2] == 1
    contested = replace(
        ample,
        buildings=(*ample.buildings, Building(6, 1)),
        roads=(*ample.roads, *(Road(e, 1) for e in (3, 4, 5))),
    )
    contested_position = _Position(contested, TARGET)
    assert set(contested_position.deadlines) == {1}
    assert _line(contested_position, "MONOPOLY", True)[2] == 0
