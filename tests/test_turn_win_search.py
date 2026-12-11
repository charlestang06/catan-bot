"""Mechanics that must be certified before overriding the race teacher."""

from dataclasses import replace
from types import SimpleNamespace

from catan_bot.adapters.colonist.v13_live import LiveV13
from catan_bot.adapters.observation_io import observation_to_dict, view_from_dict
from catan_bot.board import BoardSpec, Port, RulesConfig
from catan_bot.contracts import Action, Building, DecisionContext, Observation, PublicPlayer, Road
from catan_bot.race_to_ten import RaceDecision, RaceRoot
from catan_bot.turn_win_search import TurnWinPolicy, prove_turn_route, search_turn_win


def _view(*, bank=None, points=9):
    board = replace(BoardSpec.from_hexes(((0, 0),)), ports=(Port((0, 1), "SHEEP", 2),))
    hand = (0, 0, 4, 0, 3)
    trade = Action("MARITIME_TRADE", give=(0, 0, 2, 0, 0), receive=(0, 0, 0, 1, 0))
    return Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 1, turn_number=4, has_rolled=True),
        (PublicPlayer(0, points, sum(hand), 0),)
        + tuple(PublicPlayer(i, 7, 19, 0) for i in (1, 2, 3)),
        hand,
        (0, 0, 0, 0, 0),
        (Building(0, 0),),
        (),
        0,
        (trade, Action("END_TURN")),
        bank=bank,
    )


def _route(view):
    return (
        view.legal_actions[0],
        replace(view.legal_actions[0]),
        Action("BUILD_CITY", target=0),
    )


def test_repeated_maritime_receipt_requires_two_cards_of_bank_evidence():
    hidden = _view()
    visible = _view(bank=(6, 6, 6, 6, 7))

    assert prove_turn_route(hidden, _route(hidden)) is None
    assert search_turn_win(hidden).proof is None

    proof = search_turn_win(visible).proof
    assert proof is not None
    assert proof.route[0] is visible.legal_actions[0]
    assert proof.route == _route(visible)


def test_live_v13_finishes_through_guaranteed_bank_stock_without_using_estimates():
    estimate = _view(bank=(6, 6, 6, 6, 7))
    known_total = replace(
        estimate,
        players=(estimate.players[0], *(replace(rival, resource_count=4) for rival in estimate.players[1:])),
    )
    policy = LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None), None, None, None, None)
    cached_end = estimate.legal_actions[-1]
    policy.ordinary = estimate, cached_end
    assert policy.act(estimate) is cached_end

    tracked = replace(estimate, bank_lower_bound=(0, 0, 0, 2, 0))
    replayed = view_from_dict(observation_to_dict(tracked))
    assert replayed.bank_lower_bound == tracked.bank_lower_bound
    assert policy.act(replayed) is replayed.legal_actions[0]

    policy.ordinary = known_total, cached_end
    assert policy.propose_quote(known_total, history=None) is None
    assert policy.act(known_total) is known_total.legal_actions[0]


def test_live_v13_uses_year_of_plenty_for_a_proven_city_finish():
    base = _view()
    plenty = Action("PLAY_YEAR_OF_PLENTY", resource="WHEAT", second_resource="WHEAT")
    end = Action("END_TURN")
    own = replace(base.players[0], resource_count=3, development_count=1)
    estimate = replace(
        base,
        hand=(0, 0, 0, 0, 3),
        development=(0, 1, 0, 0, 0),
        players=(own, *(replace(rival, resource_count=6) for rival in base.players[1:])),
        bank=(15, 15, 15, 15, 14),
        legal_actions=(plenty, end),
    )
    enough = replace(
        estimate,
        players=(own, *(replace(rival, resource_count=5) for rival in base.players[1:])),
    )

    assert LiveV13._winning_route(estimate) is None
    assert LiveV13._winning_route(enough) == (plenty, Action("BUILD_CITY", target=0))
    assert LiveV13._winning_route(replace(enough, context=replace(enough.context, has_rolled=False))) is None


def test_tied_longest_road_preserves_rival_incumbent():
    view = _view(points=8)
    road = Action("BUILD_ROAD", target=4)
    hand = (1, 1, 0, 0, 0)
    own = replace(view.players[0], resource_count=2, longest_road=4)
    rival = replace(view.players[1], longest_road=5, has_longest_road=True)
    base = replace(
        view,
        hand=hand,
        roads=tuple(Road(i, 0) for i in range(4)),
        players=(own, rival, *view.players[2:]),
        legal_actions=(road, view.legal_actions[-1]),
    )

    assert search_turn_win(base).proof is None

    no_incumbent = replace(
        base,
        players=(own, replace(rival, longest_road=0, has_longest_road=False), *base.players[2:]),
    )
    proof = search_turn_win(no_incumbent).proof
    assert proof is not None
    assert proof.route == (road,)
    assert proof.route[0] is road


class _Teacher:
    def rank(self, view):
        action = view.legal_actions[0] if view.context.version == 1 else view.legal_actions[-1]
        roots = (RaceRoot(action, 48, 48, _route(view)),) if view.context.version == 1 else ()
        return RaceDecision(action, view.legal_actions[-1], roots, "race")

    def act(self, view):
        return self.rank(view).action


def test_follow_through_requires_consecutive_turn_and_returns_fresh_original():
    view = _view(bank=(6, 6, 6, 6, 7))
    next_trade = replace(view.legal_actions[0])
    after = replace(
        view,
        context=replace(view.context, version=2),
        players=(replace(view.players[0], resource_count=6), *view.players[1:]),
        hand=(0, 0, 2, 1, 3),
        legal_actions=(next_trade, view.legal_actions[-1]),
        bank=None,
    )
    policy = TurnWinPolicy(_Teacher(), search=False, follow_through=True)

    assert policy.decide(view).reason == "parent_proof"
    choice = policy.decide(after)
    assert choice.action is next_trade
    assert choice.reason == "carried_proof"

    policy.act(view)
    later = replace(after, context=replace(after.context, turn_number=8))
    assert policy.act(later) is after.legal_actions[-1]


def test_available_immediate_city_win_preempts_carried_trade():
    view = _view(bank=(6, 6, 6, 6, 7))
    policy = TurnWinPolicy(_Teacher(), search=False, follow_through=True)
    policy.act(view)

    city = Action("BUILD_CITY", target=0)
    immediate = replace(
        view,
        context=replace(view.context, version=2),
        players=(replace(view.players[0], resource_count=9), *view.players[1:]),
        hand=(0, 0, 4, 2, 3),
        legal_actions=(view.legal_actions[0], city, view.legal_actions[-1]),
        bank=(6, 5, 6, 5, 7),
    )

    choice = policy.decide(immediate)
    assert choice.action is city
    assert choice.reason == "immediate_win"


def test_unsupported_phase_leaves_parent_action_in_control():
    view = _view(bank=(6, 6, 6, 6, 7))
    after = replace(
        view,
        context=replace(view.context, kind="TRADE_RESPONSE", has_rolled=False, version=2),
    )
    policy = TurnWinPolicy(_Teacher())
    assert search_turn_win(after).proof is None
    assert prove_turn_route(after, _route(after)) is None
    assert policy.act(after) is view.legal_actions[-1]


def test_reuse_static_search_only_for_the_exact_immutable_menu():
    import weakref
    from gc import collect
    from unittest.mock import patch

    from catan_bot.planner import turn_win_search as implementation

    view = _view(bank=(6, 6, 6, 6, 7))
    same_values = replace(view, legal_actions=tuple(replace(a) for a in view.legal_actions))
    assert view == same_values and view is not same_values
    policy = TurnWinPolicy(_Teacher(), follow_through=False)
    with patch.object(implementation, "_search", wraps=implementation._search) as search:
        assert policy.has_winning_route(view)
        result = policy.decide(view)
        assert result.action is view.legal_actions[0]
        assert policy.has_winning_route(view)
        assert search.call_count == 1
        result = policy.decide(same_values)
        assert result.action is same_values.legal_actions[0]
        assert search.call_count == 2
        assert policy.has_winning_route(same_values)
        assert search.call_count == 2

    ref = weakref.ref(same_values)
    del same_values, result, search
    assert not policy.has_winning_route(
        replace(view, context=replace(view.context, kind="DISCARD"))
    )
    collect()
    assert ref() is None


def test_no_proof_cache_rechecks_changed_bank_even_at_same_version():
    view = _view(bank=(6, 6, 6, 1, 7))
    policy = TurnWinPolicy(_Teacher(), follow_through=False)
    assert not policy.has_winning_route(view)
    funded = replace(view, bank=(6, 6, 6, 6, 7))
    assert funded.context.version == view.context.version
    assert policy.has_winning_route(funded)
