"""Exercise the named waiting-cost policy and replay quote command."""

import json
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.cli import main
from colonist_rl.planner import PlannerPolicy, waiting_cost

POSITION = Path(__file__).resolve().parents[1] / "docs/experiments/waiting-cost-pricer/site-49.json"


@pytest.fixture(scope="module")
def view():
    return view_from_dict(json.loads(POSITION.read_text()))


@pytest.fixture(scope="module")
def price(view):
    price = waiting_cost.price_waiting_cost(view, 49)
    assert price is not None
    return price


@pytest.mark.parametrize("buy_card", [True, False, None])
def test_only_first_settlement_is_priced_and_repeated_observations_keep_menu_identity(
    buy_card,
    view,
    price,
    monkeypatch,
):
    calls = []
    quote = None if buy_card is None else replace(price, buy_card=buy_card)

    def record(observation, target):
        calls.append((observation, target))
        return quote

    monkeypatch.setattr(waiting_cost, "price_waiting_cost", record)
    stock = PlannerPolicy(exact_trades=False)
    actor = PlannerPolicy(waiting_cost=True)
    stock.destination_plan.remember(49, ())
    actor.destination_plan.remember(49, ())
    assert actor.trade_identity == stock.trade_identity
    assert actor.propose(view) == stock.propose(view)
    settlement = next(a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT")
    assert stock.act(view) is settlement
    assert calls == [] and stock.waiting_cost_decision is None

    selected = actor.act(view)
    kind = "BUY_DEVELOPMENT_CARD" if buy_card else "BUILD_SETTLEMENT"
    assert selected is next(a for a in view.legal_actions if a.kind == kind)
    decision = actor.waiting_cost_decision
    assert decision["price"] == (asdict(quote) if quote is not None else None)
    assert decision["stock"] == {"kind": "BUILD_SETTLEMENT", "target": 49}
    assert decision["selected"] == {"kind": kind, "target": selected.target}
    assert decision["prior_target"] == actor.destination_plan.target == 49

    repeated = replace(view, legal_actions=tuple(replace(a) for a in view.legal_actions))
    replayed = actor.act(repeated)
    assert replayed is next(a for a in repeated.legal_actions if a.kind == kind)
    assert replayed is not selected
    later = replace(view, context=replace(view.context, version=view.context.version + 1))
    assert actor.act(later) is stock.act(later)
    assert calls == [(view, 49)] and actor.waiting_cost_decision is decision


def test_certain_finish_and_jointly_payable_hand_do_not_spend_opportunity(view, price, monkeypatch):
    actor = PlannerPolicy(waiting_cost=True)
    site = next(a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT")
    with monkeypatch.context() as protected:
        protected.setattr(actor._finisher, "act", lambda observation: site)
        protected.setattr(actor._finisher, "certified_action", site)
        assert actor.act(view) is site
        assert actor.waiting_cost_decision is None
        protected.setattr(actor._finisher, "certified_action", None)
        can_pay_both = replace(view, hand=(2, 2, 2, 2, 2))
        assert actor.act(can_pay_both) is site
        assert actor.waiting_cost_decision is None

    monkeypatch.setattr(waiting_cost, "price_waiting_cost", lambda observation, target: price)
    actor.act(view)
    assert actor.waiting_cost_decision["stock"]["target"] == 49


@pytest.mark.parametrize("command", ["simulate", "evaluate"])
def test_named_cli_enables_price_per_game(command, capsys):
    status = main(
        [
            command,
            "--candidate",
            "planner",
            "--waiting-cost",
            "--games",
            "2",
            "--max-game-steps",
            "60",
        ]
    )
    result = json.loads(capsys.readouterr().out)
    assert status == 0
    assert result["candidate_identity"] == (
        "public-planner-v8+waiting-cost+fourth-seat-road-grant+protected-pricing+conditional-logit-road-dev-v1"
    )
    assert result["outcomes"][0]["waiting_cost_decision"] is None
    decision = result["outcomes"][1]["waiting_cost_decision"]
    assert decision["turn"] == 19 and decision["stock"]["target"] == 49
    assert decision["price"]["target"] == 49


def test_cli_rejects_waiting_cost_for_nonplanner(capsys):
    with pytest.raises(SystemExit) as error:
        main(["simulate", "--waiting-cost"])
    assert error.value.code == 2
    assert "--waiting-cost requires --candidate planner" in capsys.readouterr().err


@pytest.mark.parametrize("shape", ["export", "wrapped", "before", "raw"])
def test_single_site_cli_matches_public_price(shape, price, capsys, tmp_path):
    exported = json.loads(POSITION.read_text())
    record = {
        "raw": exported["observation"],
        "wrapped": {"observation": exported},
        "before": {"before": exported},
    }.get(shape, exported)
    path = tmp_path / "position.json"
    path.write_text(json.dumps(record))
    assert main(["price-wait", "--observation", str(path), "--site", "49"]) == 0
    assert json.loads(capsys.readouterr().out) == json.loads(json.dumps(asdict(price)))


def test_single_site_cli_reports_unavailable_vertex(capsys):
    assert main(["price-wait", "--observation", str(POSITION), "--site", "999"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["target"] == 999 and result["status"] == "unavailable" and result["reason"]
