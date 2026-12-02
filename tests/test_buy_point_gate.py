from dataclasses import replace

from test_race_action_disagreement_probe import _slate

from colonist_rl.buy_point_gate import prefer_point_path
from colonist_rl.contracts import Action
from colonist_rl.race_action_effects import BUY, END


def test_public_buy_gate_uses_the_original_trade_that_funds_a_city():
    root = _with_rival_pressure(_slate())
    result = prefer_point_path(root, root.legal_actions[-1])
    assert result is not None
    assert result.action is root.legal_actions[2]
    assert result.point_build_now


def test_gate_can_preserve_a_build_path_by_passing_when_no_trade_is_eligible():
    root = _slate()
    root = replace(root, legal_actions=(Action(BUY), Action(END)))
    result = prefer_point_path(root, root.legal_actions[0])
    assert result is not None
    assert result.action is root.legal_actions[-1]


def test_preserves_clinching_buy_early_buy_and_every_non_buy():
    root = _slate()
    assert prefer_point_path(root, root.legal_actions[1]) is None
    for points in (2, 9):
        root = _slate(points=points)
        assert prefer_point_path(root, root.legal_actions[-1]) is None


def _with_rival_pressure(root):
    return replace(
        root,
        players=tuple(
            replace(p, victory_points=8) if p.player_id != root.player_id else p
            for p in root.players
        ),
    )


def test_late_rival_pressure_disallows_pass():
    root = _with_rival_pressure(_slate())
    root = replace(root, legal_actions=(Action(BUY), Action(END)))
    assert prefer_point_path(root, root.legal_actions[0]) is None


def test_a_public_winning_knight_excludes_a_purchase_override():
    root = _slate(points=8)
    root = replace(
        root,
        players=tuple(
            replace(p, played_knights=2) if p.player_id == root.player_id else p
            for p in root.players
        ),
        legal_actions=(Action("PLAY_KNIGHT_CARD"), *root.legal_actions),
    )
    assert prefer_point_path(root, root.legal_actions[-1]) is None
