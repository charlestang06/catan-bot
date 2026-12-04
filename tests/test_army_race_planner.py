"""Regressions for executed settlements and the live Army purchase decision."""

import gzip
import json
from dataclasses import asdict
from pathlib import Path

import pytest

from colonist_rl.adapters.observation_io import view_from_dict
from tools import army_race_planner as model

HERE = Path(__file__).resolve().parents[1] / "docs/experiments/largest-army-race"


@pytest.fixture(scope="module")
def vertex44():
    with gzip.open(HERE / "positions/screen.jsonl.gz", "rt") as rows:
        root = next(r for r in map(json.loads, rows) if r["board"] == 998614088)
    return view_from_dict(root["observation"])


def test_affordable_exact_site_can_be_closed_by_own_adjacent_settlement(vertex44, monkeypatch):
    driver, actor, tape = model.native.public_world(vertex44, 0, "KNIGHT")
    actor.destination_plan.remember(44, ())
    planned = actor.act(vertex44)
    assert (planned.kind, planned.target) == (model.native.SITE, 44)
    purchases = []
    step = tape.step

    def record(driver, view, move):
        if view.player_id == vertex44.player_id and move.kind == model.native.SITE:
            purchases.append(
                (move.target, {a.target for a in view.legal_actions if a.kind == move.kind})
            )
        return step(driver, view, move)

    monkeypatch.setattr(tape, "step", record)
    result = model._play((driver, actor, tape), actor, model.native.BUY, 44)
    assert (43, {43, 44}) in purchases
    assert not result["site"]
    assert result["first_site_own_turn_capped_5"] == 5
    assert driver.view.context.turn_number == vertex44.context.turn_number + 17


def test_live_policy_prices_both_actions_and_keeps_the_real_plan(vertex44, monkeypatch):
    monkeypatch.setattr(model, "KNIGHT_WORLDS", 1)
    play = model._play

    def check_plan(world, actor, choice, target):
        assert actor.destination_plan.target == target == 44
        return play(world, actor, choice, target)

    monkeypatch.setattr(model, "_play", check_plan)
    actor = model.ArmyRacePlanner()
    actor.destination_plan.remember(44, ())
    selected = actor.act(vertex44)
    record = actor.waiting_cost_decision
    assert record["stock"]["target"] == 44
    assert actor.destination_plan.target == 44
    assert actor.act(vertex44) is selected
    quote = record["army_price"]
    assert asdict(model.price_army_race(vertex44, 44, record["price"])) == quote
    assert quote["evaluated"]
    assert quote["lines"]["settlement"]["site"] == 1
    assert quote["lines"]["settlement"]["first_site_own_turn_capped_5"] == 0
    assert quote["lines"]["settlement"]["site_by_own_turn"] == [1] * 5
    card = quote["lines"]["card"]
    assert sorted(card["site_by_own_turn"]) == card["site_by_own_turn"]
    assert card["site_by_own_turn"][-1] == card["site"]
    assert quote["four_turn_knight_margin"] == pytest.approx(
        quote["lines"]["card"]["utility"] - quote["lines"]["settlement"]["utility"]
    )
    assert quote["margin"] == pytest.approx(
        record["price"]["margin"]
        + quote["knight_probability"]
        * (quote["four_turn_knight_margin"] - quote["original_knight_margin"])
    )
    assert (selected.kind == model.native.BUY) == (quote["margin"] > model.prior.CUTOFF)


def test_unavailable_world_falls_back_without_reporting_recovery(vertex44, monkeypatch):
    def unavailable(*args):
        raise ValueError("cannot reproduce the public menu")

    monkeypatch.setattr(model.native, "public_world", unavailable)
    base = model.native.price_waiting_cost(vertex44, 44)
    quote = model.price_army_race(vertex44, 44, base)
    assert not quote.evaluated and quote.lines == {}
    assert (quote.margin, quote.buy_card) == (base.margin, base.buy_card)
