"""Targeted checks for the tournament Army-race experiment."""

import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest
from candidate import ArmyRacePlanner, _RivalLine, army_holder, price_army_race

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner.waiting_cost import price_waiting_cost

EXAMPLES = Path(__file__).resolve().parents[1] / "waiting-cost-pricer/extended"


def example(name):
    return view_from_dict(json.loads((EXAMPLES / name).read_bytes()))


@pytest.mark.parametrize(
    ("counts", "holder", "seat", "expected"),
    [
        ([2, 1, 0, 1], None, 0, None),
        ([3, 2, 1, 1], None, 0, 0),
        ([3, 3, 1, 1], 0, 1, 0),
        ([3, 4, 1, 1], 0, 1, 1),
    ],
)
def test_first_claim_tie_and_takeover(counts, holder, seat, expected):
    assert army_holder(counts, holder, seat) == expected


def test_distant_knight_falls_back_to_original_margin():
    view = example("championship/vertex-33.json")
    base = price_waiting_cost(view, 33)
    race = price_army_race(view, 33, base)
    assert not race.evaluated and not race.lines
    assert (race.margin, race.buy_card) == (base.margin, base.buy_card)


def test_real_public_quote_and_planner_repeat():
    view = example("horizon/vertex-32.json")
    base = price_waiting_cost(view, 32)
    race = price_army_race(view, 32, asdict(base))
    assert race.evaluated
    assert race.margin == pytest.approx(
        base.margin
        + race.knight_probability * (race.four_turn_knight_margin - race.original_knight_margin)
    )
    for line in race.lines.values():
        assert 0 <= line["held_checkpoints"] <= 1
        assert line["focal_finished"] + line["rival_finished"] <= 1
        assert 0 <= line["first_city_own_turn_capped_5"] <= 5
    planner = ArmyRacePlanner()
    site = next(a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT" and a.target == 32)
    selected = planner._price_settlement(view, site, 32)
    assert planner.act(view) is selected
    assert planner.waiting_cost_decision["army_price"] == asdict(race)
    assert (selected.kind == "BUY_DEVELOPMENT_CARD") == race.buy_card


def test_immediate_settlement_denies_rival_point_or_funds_legal_alternative():
    model = SimpleNamespace(
        options={1: ((), 0, (5,), [4] * 5)}, denial={5, 6}, neighbors={5: {6}, 9: {8}}
    )
    state = model, [0, 9, 0, 0], {1: (1, 1, 1, 1, 0)}, {1: 0}, []
    blocked = _RivalLine(state)
    assert blocked.play(1, True, (19,) * 5) == (False, 0, False)
    assert blocked.hands[1] == [1, 1, 1, 1, 0]
    open_site = _RivalLine(state)
    assert open_site.play(1, False, (19,) * 5) == (False, 1, True)
    assert open_site.hands[1] == [0] * 5
    model.options[1] = (), 0, (5, 9), [4] * 5
    alternative = _RivalLine(state)
    assert alternative.play(1, True, (19,) * 5) == (False, 1, False)
    assert alternative.closed == {8, 9}
