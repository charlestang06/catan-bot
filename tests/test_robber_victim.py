from dataclasses import replace

from colonist_rl.contracts import Action, Building, ResourceBelief
from colonist_rl.robber_victim import select_victim
from colonist_rl.simulator import corrected_game


def _root():
    view = corrected_game().reset(seed=7)
    actor = view.player_id
    wood, ore = ((actor + k) % 4 for k in (1, 2))
    actions = (
        Action("MOVE_ROBBER", target=0, partner=wood),
        Action("MOVE_ROBBER", target=0, partner=ore),
        Action("MOVE_ROBBER", target=1, partner=ore),
        Action("MOVE_ROBBER", target=0),
    )
    beliefs = []
    for seat, hand in ((wood, (1, 0, 0, 0, 0)), (ore, (0, 0, 0, 0, 1))):
        beliefs.append(ResourceBelief(seat, hand, hand, hand, (0,) * 5, True))
    return replace(
        view,
        hand=(0, 0, 0, 2, 2),
        buildings=(Building(0, actor),),
        context=replace(view.context, kind="MOVE_ROBBER", actor=actor, turn_owner=actor),
        players=tuple(
            replace(p, resource_count=1) if p.player_id in (wood, ore) else p for p in view.players
        ),
        legal_actions=actions,
        beliefs=tuple(beliefs),
    )


def test_steal_that_funds_city_changes_only_exact_victim():
    view = _root()
    choice = select_victim(view, view.legal_actions[0])
    assert choice.action is view.legal_actions[1]
    assert choice.action.target == view.legal_actions[0].target
    assert choice.scores[1].own_progress == 1


def test_keeps_no_victim_and_single_victim_on_the_original_tile():
    view = _root()
    assert select_victim(view, view.legal_actions[-1]) is None
    assert select_victim(view, view.legal_actions[2]) is None


def test_leading_rival_breaks_identical_resource_outlook():
    view = _root()
    rival = view.legal_actions[1].partner
    view = replace(
        view,
        hand=(0, 0, 0, 0, 0),
        players=tuple(
            replace(p, victory_points=8) if p.player_id == rival else p for p in view.players
        ),
    )
    assert select_victim(view, view.legal_actions[0]).action is view.legal_actions[1]
