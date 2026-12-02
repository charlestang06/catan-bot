from dataclasses import replace

from colonist_rl.contracts import Action
from tools import incumbent_turn_proof_study as study
from tools.turn_win_study import _driver


def test_route_audit_rejects_an_unoffered_target_without_advancing_match():
    driver = _driver(7, 0)
    view = driver.view
    placement = view.legal_actions[0]
    unavailable = replace(placement, target=-1)

    audit = study._audit_route(driver.env, (unavailable,))
    assert audit["status"] == "illegal_step"
    assert audit["steps"] == []
    assert driver.view == view
    assert study._audit_route(driver.env, (placement, Action("END_TURN")))["status"] != "win"


def test_paired_outcomes_record_both_switch_directions_when_board_totals_tie():
    def game(seat, baseline, treatment):
        return {
            "seat": seat,
            "raw": {"won": baseline, "winner": seat if baseline else (seat + 1) % 4},
            "raw_with_proof": {
                "won": treatment,
                "winner": seat if treatment else (seat + 1) % 4,
            },
        }

    outcomes = study._paired_outcomes(
        [
            {
                "seed": 7,
                "games": [
                    game(0, False, True),
                    game(1, True, False),
                    game(2, False, False),
                    game(3, True, True),
                ],
            }
        ]
    )

    assert outcomes["gained_games"] == [{"board_seed": 7, "seat": 0}]
    assert outcomes["lost_games"] == [{"board_seed": 7, "seat": 1}]
    assert outcomes["net_wins"] == 0
    assert outcomes["boards_with_any_final_winner_change"] == 1
    assert outcomes["board_bootstrap_95_interval"] == [0, 0]
