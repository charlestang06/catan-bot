from dataclasses import replace

from catan_bot.adapters.colonist import stock_belief
from catan_bot.adapters.colonist.canvas_board import CanvasPosition
from catan_bot.adapters.colonist.canvas_ledger import CanvasLedger, CanvasOffer, CanvasPlayer
from catan_bot.adapters.colonist.logs import normalize_snapshot
from catan_bot.adapters.colonist.stock_belief import StockTracker
from catan_bot.board import BoardSpec
from catan_bot.contracts import ZERO


def _row(*parts):
    return {"tokens": [
        {"kind": "icon", "alt": part[0]} if isinstance(part, tuple)
        else {"kind": "text", "text": part}
        for part in parts
    ]}


def _ledger(hand, other_cards, rows, *, dev=0, displayed_bank=None):
    players = (
        CanvasPlayer("red", True, 0, sum(hand), 0, 0, 0, "Guest"),
        CanvasPlayer("blue", False, 0, other_cards, dev, 0, 0, "Blue"),
        CanvasPlayer("green", False, 0, 0, 0, 0, 0, "Green"),
        CanvasPlayer("orange", False, 0, 0, 0, 0, 0, "Orange"),
    )
    stock = [19 - n for n in hand]
    for _ in range(other_cards):
        stock[max(range(5), key=stock.__getitem__)] -= 1
    if displayed_bank is not None:
        # Supply a valid point estimate as the parser would do.
        for i, actual in enumerate(displayed_bank):
            if actual is not None:
                assert actual == stock[i]
    return CanvasLedger(
        "Your Turn", "red", tuple(stock), 25 - dev, players, hand, ZERO,
        feed=normalize_snapshot(rows), bank_visible=False, deck_visible=False,
        displayed_bank=displayed_bank,
    )


def _position(buildings=(), roads=()):
    board = BoardSpec.from_hexes(((0, 0),), ("WOOD",), (8,))
    return CanvasPosition(board, (), (), buildings, roads)


def test_opening_second_settlement_updates_exact_stock_without_log():
    tracker = StockTracker()
    before = _ledger(ZERO, 0, [])
    tracker.observe(before, _position(((0, "blue", 1),)), opening=True)
    assert tracker.bank.exact and tracker.bank.estimate == (19,) * 5

    after = _ledger(ZERO, 1, [])
    observed = tracker.observe(after, _position(((0, "blue", 1), (2, "blue", 1))), opening=True)
    assert tracker.bank.exact
    assert observed.bank == (18, 19, 19, 19, 19)
    assert tracker.deck.lower == tracker.deck.upper == 25


def test_track_production_build_purchase_and_development_play_without_double_counting():
    tracker = StockTracker()
    rows = [_row("An opening message")]
    position = _position()
    tracker.observe(_ledger(ZERO, 0, rows), position, opening=True)

    rows += [_row("Blue got ", ("Wool",), ("Grain",), ("Ore",), ("Lumber",), ("Brick",))]
    stock = tracker.observe(_ledger(ZERO, 5, rows), position, opening=False)
    assert tracker.bank.exact and stock.bank == (18,) * 5
    assert stock.deck == 25

    rows += [_row("Blue bought ", ("Development Card",))]
    stock = tracker.observe(_ledger(ZERO, 2, rows, dev=1), position, opening=False)
    assert tracker.bank.exact and stock.bank == (18, 18, 19, 19, 19)
    assert tracker.deck.lower == tracker.deck.upper == 24
    assert tracker.observe(_ledger(ZERO, 2, rows, dev=1), position, opening=False) == stock

    position = replace(position, roads=((0, "blue"),))
    stock = tracker.observe(_ledger(ZERO, 0, rows, dev=1), position, opening=False)
    assert tracker.bank.exact and stock.bank == (19,) * 5

    rows += [_row("Blue used Road Building ", ("Road Building",))]
    position = replace(position, roads=((0, "blue"), (1, "blue")))
    stock = tracker.observe(_ledger(ZERO, 0, rows), position, opening=False)
    assert stock.bank == (19,) * 5
    assert tracker.deck.lower == tracker.deck.upper == 24


def test_midgame_belief_uses_late_receipts_and_private_inventory_bounds():
    tracker = StockTracker()
    rows = [_row("A visible anchor")]
    position = _position()
    tracker.observe(
        _ledger((4, 0, 0, 0, 0), 1, rows, displayed_bank=(15, None, None, None, None)),
        position, opening=False,
    )
    assert tracker.bank.lower[0] == tracker.bank.upper[0] == 15
    assert not tracker.bank.exact

    after_trade = _ledger((0, 1, 0, 0, 0), 1, rows)
    estimated = tracker.observe(after_trade, position, opening=False)
    assert sum(estimated.bank) == 93
    assert estimated.bank[1] <= 18
    assert tracker.bank.lower[0] == 18

    rows += [_row(
        "Guest gave bank ", *(("Lumber",),) * 4, " and took ", ("Brick",),
    )]
    tracker.observe(_ledger((0, 1, 0, 0, 0), 1, rows), position, opening=False)
    assert tracker.bank.lower[0] == tracker.bank.upper[0] == 19


def test_year_of_plenty_draw_uses_the_visible_bank_receipt_with_hidden_counts():
    tracker = StockTracker()
    position = _position()
    rows = [_row("An opening message")]
    tracker.observe(_ledger(ZERO, 0, rows), position, opening=True)
    rows += [
        _row("Guest used Year of Plenty ", ("Year of Plenty",)),
        _row("Guest took from bank ", ("Grain",), ("Grain",)),
    ]
    stock = tracker.observe(_ledger((0, 0, 0, 2, 0), 0, rows), position, opening=False)
    assert tracker.bank.exact
    assert stock.bank == (19, 19, 19, 17, 19)


def test_shortage_pins_hidden_lumber_and_tracks_later_flows():
    tracker = StockTracker()
    position = _position()
    rows = [_row("A visible anchor")]
    tracker.observe(_ledger(ZERO, 19, rows), position, opening=False)
    assert tracker.bank.upper[0] > 0

    rows.append(_row("Not enough ", ("lumber",), " for all players. 0 are left, and 6 were needed."))
    observed = tracker.observe(_ledger(ZERO, 19, rows), position, opening=False)
    assert observed.bank[0] == tracker.bank.lower[0] == tracker.bank.upper[0] == 0
    assert sum(observed.bank) == 76

    rows.append(_row("Blue discarded ", ("Lumber",), ("Lumber",)))
    rows.append(_row("Blue got ", ("Lumber",)))
    ledger = _ledger(ZERO, 18, rows)
    observed = tracker.observe(ledger, position, opening=False)
    assert observed.bank[0] == tracker.bank.lower[0] == tracker.bank.upper[0] == 1
    assert tracker.observe(ledger, position, opening=False) == observed


def test_shortage_uses_only_flows_after_the_report_in_the_same_capture():
    tracker = StockTracker()
    position = _position()
    rows = [_row("A visible anchor")]
    tracker.observe(_ledger(ZERO, 17, rows), position, opening=False)
    rows += [
        _row("Blue got ", ("Ore",)),
        _row("Not enough ", ("ore",), " for all players. 1 is left, and 3 were needed."),
        _row("Blue discarded ", ("Ore",), ("Ore",)),
    ]
    observed = tracker.observe(_ledger(ZERO, 16, rows), position, opening=False)
    assert observed.bank[4] == tracker.bank.lower[4] == tracker.bank.upper[4] == 3


def test_shortage_leaves_room_for_unordered_road_payment():
    tracker = StockTracker()
    position = _position()
    rows = [_row("A visible anchor")]
    tracker.observe(_ledger(ZERO, 21, rows), position, opening=False)
    rows.append(_row("Not enough ", ("lumber",), " for all players. 0 are left, and 6 were needed."))
    tracker.observe(_ledger(ZERO, 19, rows), replace(position, roads=((0, "blue"),)), opening=False)
    assert (tracker.bank.lower[0], tracker.bank.upper[0]) == (0, 1)


def test_unknown_discard_and_feed_gap_widen_belief_without_blocking():
    tracker = StockTracker()
    position = _position()
    rows = [_row("A visible anchor")]
    tracker.observe(_ledger(ZERO, 0, rows), position, opening=True)
    rows += [_row("Blue got ", *(("Wool",),) * 4)]
    tracker.observe(_ledger(ZERO, 4, rows), position, opening=False)
    assert tracker.bank.exact and tracker.bank.estimate[2] == 15

    rows += [_row("Blue discarded ", ("Card back",))]
    trimmed = tracker.observe(_ledger(ZERO, 3, rows), position, opening=False)
    # The only four non-bank resources were all wool, so even the opaque return is resolved.
    assert tracker.bank.exact and trimmed.bank[2] == 16

    gap = tracker.observe(_ledger(ZERO, 4, [_row("Disjoint feed")]), position, opening=False)
    assert sum(gap.bank) == 91
    assert tracker.bank.lower[2] == 15 and tracker.bank.upper[2] == 19
    assert not tracker.bank.exact


def test_tracker_reanchors_after_a_permanent_log_gap(monkeypatch):
    next_time = iter((0, 1, 4, 5))
    monkeypatch.setattr(stock_belief, "monotonic", lambda: next(next_time))
    tracker = StockTracker()
    position = _position()
    tracker.observe(_ledger(ZERO, 0, [_row("Start")]), position, opening=True)
    rows = [_row("Disjoint feed")]
    midgame = _ledger(ZERO, 4, rows)
    tracker.observe(midgame, position, opening=False)
    tracker.observe(midgame, position, opening=False)

    rows += [_row("Blue got ", ("Brick",))]
    stock = tracker.observe(_ledger(ZERO, 5, rows), position, opening=False)
    assert tracker.bank.upper[1] == 18
    assert stock.bank[1] == 17


def test_midgame_deck_subtracts_visible_special_plays_even_after_the_feed_moves_on():
    tracker = StockTracker()
    position = _position()
    rows = [
        _row("Blue used Road Building ", ("Road Building",)),
        _row("Blue used Monopoly ", ("Monopoly",)),
    ]
    ledger = _ledger(ZERO, 0, rows, dev=4)
    assert tracker.observe(ledger, position, opening=False).deck == 19
    assert tracker.observe(ledger, position, opening=False).deck == 19
    gap = replace(ledger, feed=normalize_snapshot([_row("A new feed window")]))
    assert tracker.observe(gap, position, opening=False).deck == 19


def test_incoming_offer_constrains_hidden_stock_until_the_row_closes():
    tracker = StockTracker()
    position = _position()
    ledger = _ledger(ZERO, 5, [])
    offer = CanvasOffer(
        "blue", (0, 0, 0, 0, 3), (1, 0, 0, 0, 0), (), row_id="row-1",
        recipient="red", replies=(("icon_x", (10, 20)),),
    )
    offered = replace(ledger, prompt="Answer Trade", offers=(offer,))
    estimate = tracker.observe(offered, position, opening=False)
    assert estimate.bank[4] == 16
    assert sum(estimate.bank) == 90
    assert tracker.observe(ledger, position, opening=False).bank == ledger.bank


def test_new_offer_overrides_hidden_stock_while_answered_row_is_visible():
    tracker = StockTracker()
    position = _position()
    ledger = replace(_ledger(ZERO, 5, []), bank=(19, 18, 18, 18, 17))
    tracker.observe(ledger, position, opening=False)

    old = CanvasOffer(
        "blue", (0, 1, 0, 0, 0), (0, 0, 0, 1, 0), (), row_id="old",
        recipient="red", replies=(("icon_check", (10, 20)),),
    )
    live = replace(old, give=(1, 0, 0, 0, 0), row_id="live",
                   replies=(("icon_x", (10, 40)), ("icon_check", (20, 40))))
    offered = replace(ledger, prompt="Answer Trade", offers=(old, live))
    adjusted = tracker.observe(offered, position, opening=False)
    assert adjusted.bank[0] == 18
    assert sum(adjusted.bank) == sum(ledger.bank)
    assert tracker.observe(ledger, position, opening=False).bank == ledger.bank
