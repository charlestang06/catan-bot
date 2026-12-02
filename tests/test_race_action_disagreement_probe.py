from dataclasses import replace

import pytest
from test_race_action_effects import _live_buy_root

from colonist_rl.contracts import Action
from colonist_rl.race_action_effects import BUY, END, TRADE
from tools.race_action_disagreement_probe import (
    board_jobs,
    fit_kind_means,
    inspect_root,
    score_case,
)


def _slate(points=5):
    _, view = _live_buy_root()
    hand = (4, 0, 1, 3, 2)
    wrong = Action(TRADE, give=(4, 0, 0, 0, 0), receive=(0, 1, 0, 0, 0))
    useful = replace(wrong, receive=(0, 0, 0, 0, 1))
    legal = (wrong, Action(END), useful, Action(BUY))
    players = tuple(
        replace(p, resource_count=sum(hand), victory_points=points)
        if p.player_id == view.player_id
        else p
        for p in view.players
    )
    return replace(view, hand=hand, players=players, legal_actions=legal)


def test_same_kind_raw_trade_off_slate_is_an_exact_disagreement():
    view = _slate()
    selection = inspect_root(view, view.legal_actions[0])
    assert selection.status == "off_slate"
    assert selection.nominees == (1, 2, 3)
    assert selection.indices == (1, 2, 3)
    assert selection.raw_index == 0
    assert selection.short_index in selection.indices


def test_public_win_proof_excludes_reachable_winning_city():
    view = _slate(points=9)
    selection = inspect_root(view, view.legal_actions[0])
    assert selection.status == "known_finish"
    assert selection.proof_status == "proved"


def _label(feasible=False, point=False, rival=False):
    return {
        "own_feasible": feasible,
        "own_point": point,
        "rival_point": rival,
        "rival_win": False,
        "own_win": False,
    }


def _case(end, alternative, kind):
    return {
        "kinds": (END, kind),
        "indices": (1, 2),
        "raw_index": 1,
        "short_index": 2,
        "short_scores": (0.25, 0.5),
        "outcomes": ((end, alternative),) * 4,
    }


def test_action_kind_means_balance_boards_and_score_actual_points():
    beneficial = _case(_label(), _label(True, False), TRADE)
    harmful = _case(_label(True, True), _label(False, False, True), TRADE)
    packets = ({"cases": [beneficial] * 3}, {"cases": [harmful]})
    training = fit_kind_means(packets)
    assert training[TRADE] == {"cases": 4, "boards": 2, "mean": pytest.approx(-0.25)}
    assert training[BUY] == {"cases": 0, "boards": 0, "mean": None}

    holdout = score_case(beneficial, training)
    assert holdout["methods"]["train_kind_means"]["action"] == END
    assert holdout["methods"]["short_search"]["action"] == TRADE
    assert holdout["methods"]["short_search"]["utility"]["regret"] == 0
    assert holdout["methods"]["short_search"]["own_point"]["ordered_pairs"] == 0


def test_fixed_board_roles_are_disjoint_and_seats_rotate():
    jobs = board_jobs()
    assert [seed for role, seed, _ in jobs if role == "train"] == list(range(169130000, 169130016))
    assert [seed for role, seed, _ in jobs if role == "holdout"] == list(
        range(169130100, 169130112)
    )
    assert all(seed % 4 == seat for _, seed, seat in jobs)
