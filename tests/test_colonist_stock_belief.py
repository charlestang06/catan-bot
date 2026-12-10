from dataclasses import replace

from catan_bot.adapters.colonist import stock_belief
from catan_bot.adapters.colonist.canvas_board import CanvasPosition
from catan_bot.adapters.colonist.canvas_ledger import CanvasLedger, CanvasPlayer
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
