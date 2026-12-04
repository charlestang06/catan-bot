import json
from dataclasses import replace
from pathlib import Path

import pytest

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import DEVELOPMENT_CARDS, RESOURCES, Action
from colonist_rl.planner import v10_rollout_planner as rollout


@pytest.fixture(scope="module")
def view():
    source = (
        Path(__file__).parents[1]
        / "docs/experiments/waiting-cost-pricer/extended/horizon/vertex-32.json"
    )
    original = view_from_dict(json.loads(source.read_bytes()))
    # This archived fixture predates public deck counts; construct an explicitly
    # hypothetical 15-card stock for the material and terminal-replay tests.
    return replace(original, development_cards_remaining=15)


def test_public_root_exact_menu_materials_and_winner_are_reproducible(view):
    root = rollout._root(view)
    world = rollout._world(view, root, 31835)
    game, menu = world
    assert set(menu) == set(view.legal_actions)
    state = game.state
    for i, r in enumerate(RESOURCES):
        assert (
            state.resource_freqdeck[i]
            + sum(state.player_state[f"P{q}_{r}_IN_HAND"] for q in range(4))
            == view.rules.bank_resources[i]
        )
    for p in view.players:
        hand = tuple(state.player_state[f"P{p.player_id}_{r}_IN_HAND"] for r in RESOURCES)
        assert sum(hand) == p.resource_count
        assert (
            sum(state.player_state[f"P{p.player_id}_{c}_IN_HAND"] for c in DEVELOPMENT_CARDS)
            == p.development_count
        )
        if p.player_id == view.player_id:
            assert hand == view.hand
        else:
            for face in DEVELOPMENT_CARDS[:4]:
                assert state.player_state[f"P{p.player_id}_{face}_OWNED_AT_START"] == bool(
                    state.player_state[f"P{p.player_id}_{face}_IN_HAND"]
                )
            belief = next(b for b in view.beliefs if b.player_id == p.player_id)
            assert all(
                lo <= n <= hi for n, lo, hi in zip(hand, belief.lower, belief.upper, strict=True)
            )
    assert len(state.development_listdeck) == 15
    buy = next(a for a in menu if a.kind == "BUY_DEVELOPMENT_CARD")
    saved_deck = state.development_listdeck.copy()
    winner = rollout._finish(world, buy, 77133)
    assert winner in range(4)
    assert winner == rollout._finish(world, buy, 77133)
    assert state.development_listdeck == saved_deck
    assert rollout._finish(world, buy, 77133, max_steps=0) is None


def test_refuses_inconsistent_menu_supply_and_physical_pieces(view):
    root = rollout._root(view)
    fake = replace(view, legal_actions=(*view.legal_actions, Action("ROLL")))
    assert rollout._world(fake, root, 132) is None
    assert rollout._world(replace(view, development_cards_remaining=25), root, 132) is None
    player, *others = view.players
    assert rollout._root(replace(view, players=(replace(player, roads_left=0), *others))) is None


def test_dominating_alternative_is_cached_and_unfinished_pairs_abstain(view, monkeypatch):
    player = next(p for p in view.players if p.player_id == view.player_id)
    public = replace(
        view,
        players=tuple(replace(p, victory_points=5) if p == player else p for p in view.players),
    )
    incumbent = next(a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT")
    monkeypatch.setattr(rollout, "_root", lambda v: True)
    monkeypatch.setattr(rollout, "_world", lambda *args: True)
    monkeypatch.setattr(
        rollout, "_finish", lambda w, a, seed: (view.player_id + int(a == incumbent)) % 4
    )
    chooser = rollout.RolloutChooser()
    move = chooser.choose(public, incumbent)
    assert move in public.legal_actions and move != incumbent
    assert chooser.choose(public, incumbent) is move and chooser.calls == 1
    monkeypatch.setattr(rollout, "_finish", lambda *args: None)
    other = rollout.RolloutChooser()
    assert other.choose(public, incumbent) is incumbent
    assert other.last_result["unfinished_pair"] == 1
