from dataclasses import replace

import pytest

from colonist_rl.contracts import Action
from colonist_rl.dynamic_play import dynamic_v9_identity, dynamic_v9_player
from colonist_rl.simulator import FourPlayerGame


@pytest.mark.parametrize(("name", "mode"), [
    ("v9", "value"), ("v9-discard-value", "value"), ("v9-discard-search", "search"),
])
def test_dynamic_player_routes_only_actual_discards_to_the_selected_mode(monkeypatch, name, mode):
    from colonist_rl.planner import v9_discard_policy

    calls = []

    class Probe:
        def __init__(self, *, search):
            self.search = search

        def act(self, view):
            calls.append((self.search, view))
            return view.legal_actions[-1]

    monkeypatch.setattr(v9_discard_policy, "DiscardPlanner", Probe)
    player = dynamic_v9_player(name)
    assert dynamic_v9_identity(name) == (
        f"v9-neural-economic-value+robber-forecast+discard-{mode}+purchase-market-v1"
    )
    opening = FourPlayerGame().reset(seed=7157)
    assert player.act(opening) is dynamic_v9_player().act(opening)
    assert not calls
    view = replace(
        opening,
        context=replace(opening.context, kind="DISCARD", discard_remaining=4),
        hand=(5, 3, 0, 0, 0),
        legal_actions=(Action("DISCARD_RESOURCE", resource="WOOD"),
                       Action("DISCARD_RESOURCE", resource="BRICK")),
    )
    assert player.act(view) is view.legal_actions[-1]
    assert calls == [(mode == "search", view)]
