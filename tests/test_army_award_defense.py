from dataclasses import replace

from colonist_rl.army_award_defense import choose_army_defense
from colonist_rl.contracts import Action, Building
from colonist_rl.simulator import corrected_game


def _root(*, rival_knights=2, rival_cards=3, rival_vp=7):
    view = corrected_game().reset(7)
    actor = view.player_id
    rival = (actor + 1) % 4
    players = tuple(
        replace(p, played_knights=3, has_largest_army=True, victory_points=6)
        if p.player_id == actor
        else replace(
            p, played_knights=rival_knights, development_count=rival_cards, victory_points=rival_vp
        )
        if p.player_id == rival
        else p
        for p in view.players
    )
    return replace(
        view,
        players=players,
        development=(1, 0, 0, 0, 0),
        hand=(0, 0, 1, 1, 1),
        legal_actions=(
            Action("PLAY_KNIGHT_CARD"),
            Action("BUY_DEVELOPMENT_CARD"),
            Action("END_TURN"),
        ),
        context=replace(
            view.context, kind="PLAY_TURN", actor=actor, turn_owner=actor, has_rolled=True
        ),
    )


def test_rival_one_behind_can_only_tie_on_their_next_turn():
    view = _root()
    knight, buy, end = view.legal_actions

    def ordinary(filtered):
        assert knight not in filtered.legal_actions
        return buy

    result = choose_army_defense(view, knight, ordinary)
    assert result.action is buy
    assert result.reason == "save_safe_knight"
    assert not result.threats
    assert choose_army_defense(view, end, ordinary) is None


def test_clinching_tied_rival_creates_priority_for_exact_playable_knight():
    view = _root(rival_knights=3, rival_cards=1, rival_vp=8)
    knight, buy, _ = view.legal_actions
    result = choose_army_defense(view, buy, lambda _: buy)
    assert result.action is knight
    assert result.reason == "block_possible_win"
    assert result.threats[0].could_win


def test_economic_action_can_precede_nonterminal_defense_but_pass_cannot():
    view = _root(rival_knights=3, rival_cards=1)
    knight, buy, end = view.legal_actions
    assert choose_army_defense(view, buy, lambda _: buy) is None
    assert choose_army_defense(view, end, lambda _: buy).action is knight
    assert choose_army_defense(replace(view, legal_actions=(buy, end)), end, lambda _: buy) is None


def test_ordinary_robber_release_and_immediate_win_are_preserved():
    view = _root()
    knight, buy, end = view.legal_actions
    tile, vertices = next(
        (tile, vertices)
        for tile, vertices in zip(view.board.tiles, view.board.tile_vertices)
        if tile.number
    )
    blocked = replace(view, robber_tile=tile.id, buildings=(Building(vertices[0], view.player_id),))
    assert choose_army_defense(blocked, knight, lambda _: buy) is None

    view = _root(rival_knights=3, rival_cards=1, rival_vp=8)
    city = Action("BUILD_CITY", target=0)
    own_wins = replace(
        view,
        legal_actions=(*view.legal_actions, city),
        players=tuple(
            replace(p, victory_points=9) if p.player_id == view.player_id else p
            for p in view.players
        ),
    )
    assert choose_army_defense(own_wins, city, lambda _: end) is None
