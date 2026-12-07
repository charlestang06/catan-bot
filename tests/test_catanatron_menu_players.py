from types import SimpleNamespace

import pytest

from colonist_rl.adapters.catanatron_players import (
    CATANATRON_PLAYERS,
    CatanatronMenuPlayer,
)
from colonist_rl.contracts import Action
from colonist_rl.simulator import FourPlayerGame
from colonist_rl.training import _lineup


@pytest.mark.parametrize("name", CATANATRON_PLAYERS)
def test_upstream_player_round_trips_opening_and_rejects_market_offer(name):
    env = FourPlayerGame()
    env.reset(seed=986120601)
    view = env.observe()
    player = CatanatronMenuPlayer(name, view.player_id, seed=41)
    selected = player.act(view)
    assert selected in view.legal_actions
    if name == "catanatron-simple":
        assert selected == view.legal_actions[0]

    reject = Action("REJECT_TRADE")
    market_view = SimpleNamespace(legal_actions=(Action("ACCEPT_TRADE"), reject))
    assert player.act(market_view) == reject


def test_shared_evaluator_accepts_catalog_menu_lineup():
    assert _lineup(CATANATRON_PLAYERS, allow_native=True) == CATANATRON_PLAYERS


def test_stochastic_menu_players_use_independent_reproducible_streams():
    env = FourPlayerGame()
    env.reset(seed=986120601)
    view = env.observe()
    for name in ("catanatron-random", "catanatron-weighted-random"):
        first = CatanatronMenuPlayer(name, view.player_id, seed=31)
        second = CatanatronMenuPlayer(name, view.player_id, seed=31)
        assert [first.act(view) for _ in range(10)] == [second.act(view) for _ in range(10)]
