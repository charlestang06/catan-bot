"""Exercise actual public reconstruction and the bounded Monte Carlo decision."""

import importlib.util
import json
import sys
from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

import pytest

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import DEVELOPMENT_CARDS, VisibleEvent
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.waiting_cost import price_waiting_cost

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("continuations_for_test", HERE / "candidate.py")
model = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = model
SPEC.loader.exec_module(model)
INPUTS = HERE.parent / "waiting-cost-pricer" / "extended"


def root(name="horizon/vertex-32.json"):
    return view_from_dict(json.loads((INPUTS / name).read_bytes()))


def test_reconstructed_board_hands_hidden_deck_and_same_future():
    view = root()
    world = model.public_world(view, 700, "KNIGHT")
    first, actor, tape = world
    second, other_actor, other_tape = deepcopy(world)
    assert type(actor) is type(other_actor) is PlannerPolicy
    assert all(type(p) is PlannerPolicy for p in first.policies.values())
    assert first.view.board == view.board
    assert first.view.legal_actions == view.legal_actions
    assert first.view.events == view.events
    assert first.view.players == view.players
    assert tape.seed == other_tape.seed
    first.env.assert_resource_conservation()
    deck = first.env.game.state.development_listdeck
    assert deck == second.env.game.state.development_listdeck and deck[-1] == "KNIGHT"
    inventory = Counter(deck)
    for seat in range(4):
        player = first.env.observe(seat)
        assert player.hand == first.env._hand(seat)
        assert player.beliefs[seat].exact
        assert player.own_victory_points < view.rules.victory_points
        if seat != view.player_id:
            inventory.update(dict(zip(DEVELOPMENT_CARDS, player.development)))
    assert inventory == model._inventory(view)
    card = next(a for a in first.view.legal_actions if a.kind == model.BUY)
    site = next(a for a in second.view.legal_actions if a.kind == model.SITE and a.target == 32)
    buy = tape.step(first, first.view, card)
    settle = other_tape.step(second, second.view, site)
    assert buy.observation.development[0] == view.development[0] + 1
    assert len(second.env.game.state.development_listdeck) == len(deck) + 1
    assert any(b.vertex == 32 and b.owner == view.player_id for b in settle.observation.buildings)
    assert len(view.roads) == len(first.view.roads)


def test_forced_faces_have_nonzero_weight_and_the_named_first_draw():
    view = root()
    weights = model._face_probabilities(view)
    counts = model._schedule(weights)
    assert sum(weights.values()) == pytest.approx(1)
    assert sum(counts.values()) == model.PAIRS
    assert set(counts) == {face for face, p in weights.items() if p > 0}
    for face in counts:
        driver, _, _ = model.public_world(view, 701, face)
        assert driver.env.game.state.development_listdeck[-1] == face


def test_private_event_redaction_and_public_resource_floors():
    from dataclasses import replace

    view = replace(
        root(),
        player_id=1,
        events=(
            VisibleEvent(1, "ROLL", 0, 3, receive=(1, 0, 0, 0, 0)),
            VisibleEvent(2, "STEAL", 1, 3, "WOOD", 1),
            VisibleEvent(3, "DISCARD", 1, resource="WOOD", count=1),
        ),
    )
    hidden = model._public_events(view, 0)
    assert hidden[1].resource is None and hidden[2].resource is None
    assert model._public_events(view, 3)[1].resource == "WOOD"
    assert model._public_events(view, 3)[2].resource is None
    assert model._public_events(view, 1) == view.events
    assert model._public_floors(hidden) == [[0] * 5 for _ in range(4)]


def test_outside_race_preserves_original_decision_without_sampling(monkeypatch):
    view = root("championship/vertex-33.json")
    base = price_waiting_cost(view, 33)
    army = model.ARMY.price_army_race(view, 33, base)
    assert not army.evaluated

    def unexpected(*_):
        raise AssertionError("sampled inactive race")

    monkeypatch.setattr(model, "public_world", unexpected)
    decision = model.price_continuation(view, 33, asdict(base), asdict(army))
    assert not decision.evaluated and decision.worlds == 0
    assert decision.buy_card == army.buy_card and decision.lines == {}


@pytest.mark.parametrize("card_wins,prior,expected", [(True, False, True), (False, False, False)])
def test_weighted_terminal_rule_and_prior_in_tie_band(monkeypatch, card_wins, prior, expected):
    view = root()
    base = {"buy_card": False}
    army = {"evaluated": True, "buy_card": prior}
    monkeypatch.setattr(model, "public_world", lambda v, s, face: (v.player_id, face))

    def continuation(world, choice, _target):
        seat, face = world
        assert face in DEVELOPMENT_CARDS
        win = seat if choice == model.BUY and card_wins else (seat + 1) % 4
        return {"win_by_seat": [int(q == win) for q in range(4)]}

    monkeypatch.setattr(model, "_continuation", continuation)
    price = model.price_continuation(view, 32, base, army)
    assert price.evaluated and price.buy_card == expected
    assert price.margin == pytest.approx(int(card_wins))
    assert price.lines["card"]["win_by_seat"][view.player_id] == pytest.approx(int(card_wins))
    assert sum(price.face_counts.values()) == model.PAIRS
