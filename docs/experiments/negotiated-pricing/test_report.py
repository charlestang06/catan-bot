"""Scoring regressions for the recorded prices, actual transfers and hypothetical fills."""

from copy import deepcopy

import pytest
import report

WOOD = [1, 0, 0, 0, 0]
WHEAT = [0, 0, 0, 1, 0]
TWO_WOOD = [2, 0, 0, 0, 0]


def quote(turn, ordinal, give, seller):
    return [turn, 0, ordinal, [1], give, WHEAT, [[1, seller == 1]], seller, []]


def row():
    return {
        "focal": 0,
        "field": "v9",
        "profile": "first_accept",
        "board_seed": 7,
        "winner": 1,
        "censored": False,
        "points": [8, 10, 3, 5],
        "focal_timing": {},
        "seats": [{}, {}, {}, {}],
        "quote_journal": [
            quote(8, 1, WOOD, None),
            quote(8, 2, TWO_WOOD, 1),
            quote(12, 1, WOOD, 1),
            quote(16, 1, TWO_WOOD, 1),
        ],
        "focal_quote_versions": [4, 4, 11, 17],
        "matched_price_probes": [
            {
                "turn": t,
                "version": v,
                "reference": {
                    "give": TWO_WOOD,
                    "receive": WHEAT,
                    "audience": [1],
                    "replies": [[1, True]],
                    "partner": 1,
                },
            }
            for t, v in [(8, 4), (12, 11)]
        ],
    }


def test_cheaper_deal_and_refused_probe_that_required_a_raise():
    r = row()
    counts, example = report.check_probes(r)
    assert counts["both_filled_same_seller_and_subset_payment"] == 1
    assert counts["cheaper_refused_reference_would_settle"] == 1
    assert counts["cheaper_refused_same_position_higher_retry_settled"] == 1
    assert example["turn"] == 12
    total = report.measure(r)
    assert (total["outgoing_cards_paid"], total["outgoing_cards_acquired"]) == (5, 3)
    assert total["first_1_for_1"] == 2
    assert total["first_2_for_1"] == 1
    assert total["unfilled_1_for_1_raised_for_same_ask"] == 1
    r["focal_quote_versions"][1] += 1
    counts, _ = report.check_probes(r)
    assert counts["cheaper_refused_same_position_higher_retry_settled"] == 0
    assert report.measure(r)["unfilled_1_for_1_raised_for_same_ask"] == 1


def test_detect_incomplete_evidence():
    r = row()
    r["matched_price_probes"].pop()
    with pytest.raises(ValueError, match="missing same-position"):
        report.check_probes(r)
    r = row()
    r["matched_price_probes"][0]["reference"]["partner"] = 2
    with pytest.raises(ValueError, match="unwilling reference"):
        report.check_probes(r)


def test_scored_pair_direction_and_ratio():
    control = row()
    candidate = deepcopy(control)
    candidate["winner"] = 0
    candidate["points"] = [10, 8, 3, 4]
    candidate["quote_journal"][3] = quote(16, 1, WOOD, 1)
    summary = report.summary([(control, candidate)])
    assert summary["matched_gains"] == 1
    assert summary["metrics"]["win"]["difference_per_game"] == 1
    assert summary["metrics"]["outgoing_cards_paid"]["difference_per_game"] == -1
    r = summary["ratios"]["outgoing_cards_paid_per_outgoing_cards_acquired"]
    assert r["difference"] == pytest.approx(-1 / 3)
    assert r["paired_95"] == pytest.approx([-1 / 3, -1 / 3])
    assert summary["ratios"]["first_2_for_1_settled_per_first_2_for_1"]["paired_95"] is None
