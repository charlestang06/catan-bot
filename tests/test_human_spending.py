from dataclasses import replace

from colonist_rl.board import BoardSpec, Tile
from colonist_rl.contracts import Action, Building, Road, TradeOffer
from colonist_rl.planner.human_opponent import HumanTournamentPolicy
from colonist_rl.planner.human_spending import spending_kind
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.simulator import corrected_game


def ordinary_view():
    base = corrected_game().reset(seed=407)
    actor = base.player_id
    return replace(
        base,
        context=replace(
            base.context, kind="PLAY_TURN", actor=actor, turn_owner=actor, has_rolled=True
        ),
        hand=(0, 0, 1, 2, 3),
        legal_actions=(Action("END_TURN"), Action("BUY_DEVELOPMENT_CARD")),
    )


def test_human_spending_uses_available_kinds_and_only_supported_turns():
    view = ordinary_view()
    assert spending_kind(view) in {action.kind for action in view.legal_actions}
    assert spending_kind(replace(view, context=replace(view.context, free_roads=1))) is None
    assert spending_kind(replace(view, legal_actions=(Action("END_TURN"),))) is None
    unknown = (*view.legal_actions, Action("SPECIAL_BUILD_OPTION"))
    assert spending_kind(replace(view, legal_actions=unknown)) is None


def test_human_opponent_takes_certified_win_before_scoring_spending(monkeypatch):
    view = ordinary_view()
    city = Action("BUILD_CITY", target=0)
    nearly_won = tuple(
        replace(p, victory_points=9) if p.player_id == view.player_id else p for p in view.players
    )
    view = replace(
        view,
        players=nearly_won,
        buildings=(Building(0, view.player_id),),
        legal_actions=(*view.legal_actions, city),
    )
    monkeypatch.setattr("colonist_rl.planner.human_opponent.spending_kind", lambda view: "END_TURN")
    assert HumanTournamentPolicy().act(view) is city


def expansion_view(hand):
    view = ordinary_view()
    seat = view.player_id
    rival = (seat + 1) % 4
    # From our initial road 0–1, the route 1–2–3 reaches the wheat site.
    # Vertex 2 is too close to the rival at 4, and 1–5 ends at a rival building.
    edges = ((0, 1), (1, 2), (2, 3), (2, 4), (1, 5))
    board = BoardSpec(
        (Tile(0, 0, 0, "WHEAT", 6),), tuple((v, 0) for v in range(6)), edges, ((3,),), ((),)
    )
    return replace(
        view,
        board=board,
        hand=hand,
        bank=None,
        robber_tile=0,
        buildings=(Building(0, seat), Building(4, rival), Building(5, rival)),
        roads=(Road(0, seat),),
        players=tuple(
            replace(p, resource_count=sum(hand), settlements_left=4, roads_left=14)
            if p.player_id == seat
            else p
            for p in view.players
        ),
        legal_actions=(Action("END_TURN"), Action("BUILD_ROAD", 4), Action("BUILD_ROAD", 1)),
    )


def test_expansion_can_take_two_paid_roads_to_its_first_site(monkeypatch):
    view = expansion_view((2, 2, 0, 0, 0))
    monkeypatch.setattr("colonist_rl.planner.human_opponent.spending_kind", lambda v: "BUILD_ROAD")
    policy = HumanTournamentPolicy()
    assert policy.act(view) is view.legal_actions[2]
    view = replace(
        view,
        hand=(1, 1, 0, 0, 0),
        roads=(*view.roads, Road(1, view.player_id)),
        players=tuple(
            replace(p, resource_count=2, roads_left=13) if p.player_id == view.player_id else p
            for p in view.players
        ),
        legal_actions=(Action("END_TURN"), Action("BUILD_ROAD", 4), Action("BUILD_ROAD", 2)),
    )
    assert policy.act(view) is view.legal_actions[2]


def test_practice_offers_preserve_settlement_material_and_allow_the_missing_card(monkeypatch):
    view = expansion_view((2, 1, 1, 0, 0))
    seat = view.player_id
    view = replace(
        view, roads=(*view.roads, Road(1, seat), Road(2, seat)), legal_actions=(Action("END_TURN"),)
    )
    brick_offer = TradeOffer("brick", seat, (seat + 1) % 4, (0, 1, 0, 0, 0), (0, 0, 0, 1, 0))
    wood_offer = replace(brick_offer, offer_id="wood", give=(1, 0, 0, 0, 0))
    policy = HumanTournamentPolicy()
    monkeypatch.setattr(PlannerPolicy, "propose", lambda self, v: brick_offer)
    assert policy.propose(view) is None
    monkeypatch.setattr(PlannerPolicy, "propose", lambda self, v: wood_offer)
    assert policy.propose(view) is wood_offer
    payable = replace(
        view,
        hand=(2, 1, 1, 1, 0),
        legal_actions=(Action("END_TURN"), Action("BUILD_SETTLEMENT", 3)),
    )
    assert policy.propose(payable) is None


def test_chosen_affordable_city_precedes_banking_for_an_unfunded_settlement(monkeypatch):
    view = expansion_view((5, 1, 0, 2, 3))
    seat = view.player_id
    city = Action("BUILD_CITY", 0)
    trade = Action("MARITIME_TRADE", give=(4, 0, 0, 0, 0), receive=(0, 0, 1, 0, 0))
    view = replace(
        view,
        roads=(*view.roads, Road(1, seat), Road(2, seat)),
        legal_actions=(Action("END_TURN"), city, trade),
    )
    monkeypatch.setattr("colonist_rl.planner.human_opponent.spending_kind", lambda v: "BUILD_CITY")
    assert HumanTournamentPolicy().act(view) is city
