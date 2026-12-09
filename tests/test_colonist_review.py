import json
from dataclasses import replace
from pathlib import Path

import pytest

from catan_bot.adapters.capture import read_capture
from catan_bot.adapters.colonist.review import review_decision
from catan_bot.adapters.errors import PerceptionError
from catan_bot.cli import main
from catan_bot.contracts import Action

ASSETS = Path(__file__).resolve().parents[1] / "docs/assets/colonist-walkthrough-2026-11-04"
ANNOTATION = ASSETS / "02-incoming-trade.annotation.json"
SCREENSHOT = ASSETS / "02-incoming-trade.jpg"
REVIEW = ["colonist-review", "--annotation", str(ANNOTATION), "--screenshot", str(SCREENSHOT)]
EDGE_ASSETS = ASSETS.with_name("colonist-edge-cases-2026-12-08")


@pytest.fixture
def incoming_trade():
    return read_capture(ANNOTATION, SCREENSHOT)


@pytest.mark.parametrize(("policy", "expected"), [("v8", "REJECT_TRADE"), ("v9", "REJECT_TRADE")])
def test_review_a_recorded_colonist_reply(policy, expected, capsys, incoming_trade):
    view = incoming_trade.observation
    assert view.context.offer.for_player(view.player_id) == ((0, 0, 0, 1, 0), (1, 0, 0, 0, 0))
    assert main([*REVIEW, "--policy", policy]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["policy"] == policy
    assert result["screenshot_sha256"] == incoming_trade.screenshot_sha256
    assert result["player_id"] == view.player_id
    assert result["observation_version"] == view.context.version
    assert result["phase"] == "TRADE_RESPONSE"
    assert result["action"]["kind"] == expected
    assert result["action"]["offer_id"] == view.context.offer.offer_id


def test_review_rejects_an_unmatched_screenshot(capsys):
    with pytest.raises(SystemExit) as error:
        main([*REVIEW[:-1], str(ASSETS / "01-setup-complete.jpg")])
    assert error.value.code == 2
    error_output = capsys.readouterr()
    assert error_output.out == ""
    assert "no matching verified annotation" in error_output.err


@pytest.mark.parametrize("policy", ("v8", "v9"))
def test_review_reads_the_live_road_building_replay(policy, capsys):
    image = EDGE_ASSETS / "road-04-first-edge-committed.jpg"
    annotation = image.with_suffix(".annotation.json")
    capture = read_capture(annotation, image)
    view = capture.observation
    assert view.context.free_roads == 1
    assert view.hand == (0, 0, 3, 0, 0)
    assert len(view.legal_actions) == 9
    assert main([
        "colonist-review", "--annotation", str(annotation), "--screenshot", str(image),
        "--policy", policy,
    ]) == 0
    assert Action(**json.loads(capsys.readouterr().out)["action"]) in view.legal_actions


def test_review_blocks_a_bad_offer_or_missing_decision_before_calling_policy(incoming_trade):
    view = incoming_trade.observation
    accepts_wrong_offer = replace(
        view,
        legal_actions=(view.legal_actions[0], Action("ACCEPT_TRADE", offer_id="different-offer")),
    )
    cannot_pay_offer = replace(view, hand=(1, 0, 0, 0, 1))
    wrong_seat = replace(view, player_id=view.context.turn_owner)
    no_decision = replace(view, legal_actions=())

    def unexpected_policy_call(_):
        pytest.fail("policy was called with invalid evidence")

    for invalid in (accepts_wrong_offer, cannot_pay_offer, wrong_seat, no_decision):
        with pytest.raises(PerceptionError):
            review_decision(replace(incoming_trade, observation=invalid), unexpected_policy_call)

    for unreliable in (
        replace(incoming_trade, stable=False),
        replace(incoming_trade, verified=False),
    ):
        with pytest.raises(PerceptionError, match="verified, stable"):
            review_decision(unreliable, unexpected_policy_call)


def test_review_requires_a_choice_from_the_recorded_menu(incoming_trade):
    view = incoming_trade.observation
    assert review_decision(incoming_trade, lambda observed: observed.legal_actions[1]) == Action(
        "ACCEPT_TRADE", offer_id=view.context.offer.offer_id
    )
    assert incoming_trade.observation.hand == (1, 0, 0, 1, 1)
    with pytest.raises(PerceptionError, match="outside the recorded legal menu"):
        review_decision(incoming_trade, lambda _: Action("END_TURN"))
