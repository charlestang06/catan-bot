"""Score a reproduced paid two-road nomination and reject out-of-scope judgments."""

import gzip
import json
from dataclasses import replace
from pathlib import Path

import pytest

from colonist_rl.adapters.observation_io import observation_from_dict
from colonist_rl.contracts import Action
from colonist_rl.planner.settlement_arrival import _ordered_arrival, forecast_settlement_arrival


@pytest.fixture(scope="module")
def nomination():
    archive = (
        Path(__file__).resolve().parents[1]
        / "docs/experiments/v7-improvements/roads/archive.jsonl.gz"
    )
    with gzip.open(archive, "rt") as stream:
        game = next(g for line in stream if (g := json.loads(line))["board"] == 927592042)
    site = game["sites"][0]
    return observation_from_dict(site["public_root"]), Action("BUILD_ROAD", target=15)


def test_exact_site_probability_and_first_nomination(nomination):
    view, road = nomination
    kwargs = {"site": 14, "route": (15, 16)}
    arrival = forecast_settlement_arrival(view, road, **kwargs)
    assert (arrival.site, arrival.route) == (14, (15, 16))
    assert arrival.by_two_own_turns == pytest.approx(0.14576034551072814, abs=1e-14)
    assert arrival.by_eleven_own_turns == pytest.approx(0.671839395426709, abs=1e-14)
    assert forecast_settlement_arrival(view, road, previous_sites={2, 6}, **kwargs) == arrival
    assert forecast_settlement_arrival(view, road, previous_sites={14}, **kwargs) is None


def test_only_an_exact_legal_paid_route_is_supported(nomination):
    view, road = nomination
    for site, route in [(14, ()), (14, (16, 15)), (14, (15,)), (100, (15, 16))]:
        assert forecast_settlement_arrival(view, road, site=site, route=route) is None
    for bad in [
        replace(view, context=replace(view.context, free_roads=1)),
        replace(view, context=replace(view.context, has_rolled=False)),
        replace(view, rules=replace(view.rules, victory_points=12)),
        replace(view, legal_actions=(Action("END_TURN"),)),
        replace(view, players=(view.players[0],) * 4),
        replace(view, player_id=5, context=replace(view.context, actor=5, turn_owner=5)),
        replace(view, development=()),
        replace(view, hand=()),
        replace(
            view,
            players=tuple(
                replace(p, victory_points=8) if p.player_id == view.player_id else p
                for p in view.players
            ),
        ),
        replace(
            view,
            players=tuple(
                replace(p, resource_count=100) if p.player_id != view.player_id else p
                for p in view.players
            ),
        ),
    ]:
        assert forecast_settlement_arrival(bad, road, site=14, route=(15, 16)) is None


def test_nested_deadlines_pool_only_crossed_forecasts():
    v = _ordered_arrival(10, (5,), 0.8, 0.6)
    assert v.by_two_own_turns == v.by_eleven_own_turns == (0.8 + 0.6) / 2
    v = _ordered_arrival(10, (5,), 0.3, 0.7)
    assert (v.by_two_own_turns, v.by_eleven_own_turns) == (0.3, 0.7)
