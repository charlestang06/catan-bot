import pytest

from colonist_rl.dynamic_play import dynamic_v9_player
from colonist_rl.planner.v10_rush_strategy import CityPlanner, DraftAndRush, RushDraft, RushPlanner, StratifiedRush
from colonist_rl.planner.v10_stratified_search import StratifiedSearchPlanner
from colonist_rl.v10_competing_sellers import CompetitiveSeller


@pytest.mark.parametrize("name, kind", [
    ("v10-stratified", StratifiedSearchPlanner),
    ("v10-city-first", CityPlanner),
    ("v10-rush-draft", RushDraft),
    ("v10-rush", RushPlanner),
    ("v10-draft-and-rush", DraftAndRush),
    ("v10-stratified-rush", StratifiedRush),
    ("v10-rush-seller", StratifiedRush),
])
def test_runner_routes(name, kind):
    player = dynamic_v9_player(name)
    assert type(player.stock) is kind
    assert isinstance(player, CompetitiveSeller) == (name == "v10-rush-seller")
