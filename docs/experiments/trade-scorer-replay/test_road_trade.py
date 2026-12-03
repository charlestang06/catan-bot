import unittest
from dataclasses import replace
from unittest.mock import patch

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import (
    Action, Building, DecisionContext, Observation, PublicPlayer, ResourceBelief, Road,
)
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.trades import validate_trade_offer
from road_trade import RoadTradePolicy, has_expansion_site, road_offer


def example():
    board = BoardSpec.standard(seed=7)
    first, _ = board.edges[0]
    holdings = ((2, 0, 1, 2, 1), (0, 2, 0, 0, 0), (0, 0, 0, 0, 0), (0, 0, 0, 0, 0))
    players = tuple(PublicPlayer(i, 2, sum(h), 0) for i, h in enumerate(holdings))
    beliefs = tuple(ResourceBelief(i, h, h, h, (0,)*5, True) for i, h in enumerate(holdings))
    return Observation(
        0, board, RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 24, has_rolled=True, eligible_partners=(1, 2, 3)),
        players, holdings[0], (0,)*5, (Building(first, 0),), (Road(0, 0),), 0,
        (Action("END_TURN"), Action("BUY_DEVELOPMENT_CARD")), beliefs,
    )


class RoadTradeTest(unittest.TestCase):
    def test_only_new_road_currency_retains_existing_dev(self):
        v = example()
        self.assertTrue(has_expansion_site(v))
        self.assertIsNone(PlannerPolicy().propose(v))
        offer = RoadTradePolicy().propose(v)
        self.assertTrue(validate_trade_offer(offer, v, v.context))
        self.assertEqual(offer.receive, (0, 1, 0, 0, 0))
        self.assertEqual(offer.recipient, 1)
        after = tuple(h + r - g for h, r, g in zip(v.hand, offer.receive, offer.give))
        self.assertTrue(all(after[i] >= 1 for i in (0, 1, 2, 3, 4)))

    def test_baseline_priority_and_finish_protection(self):
        v = example()
        # A real original menu can now fund a city after a 1-for-1 exchange.
        v = replace(v, hand=(1, 0, 0, 1, 3),
                    players=tuple(replace(p, resource_count=5) if p.player_id==0 else p for p in v.players),
                    legal_actions=(Action("END_TURN"),), beliefs=tuple(
                        replace(b, expected=(0,0,0,2,0), lower=(0,0,0,2,0), upper=(0,0,0,2,0))
                        if b.player_id==1 else b for b in v.beliefs))
        original = PlannerPolicy().propose(v)
        self.assertIsNotNone(original)
        self.assertEqual(RoadTradePolicy().propose(v), original)
        v = example()
        policy = RoadTradePolicy()
        with patch.object(policy._finisher, "pending_proof", return_value=object()):
            self.assertIsNone(policy.propose(v))
        with patch("road_trade.search_turn_win") as search:
            search.return_value.proof = object()
            self.assertIsNone(policy.propose(v))
        with patch("road_trade.immediate_win_action", return_value=Action("PLAY_KNIGHT_CARD")):
            self.assertIsNone(policy.propose(v))

    def test_declines_if_only_paying_recipient_would_gain_winning_city(self):
        v = example()
        hands = ((1, 0, 0, 0, 1), (0, 1, 0, 2, 2), (0,)*5, (0,)*5)
        players = tuple(replace(p, resource_count=sum(h), victory_points=9 if i==1 else 2)
                        for i, (p, h) in enumerate(zip(v.players, hands)))
        beliefs = tuple(ResourceBelief(i,h,h,h,(0,)*5,True) for i,h in enumerate(hands))
        v = replace(v, hand=hands[0], players=players, beliefs=beliefs,
                    buildings=(*v.buildings,Building(len(v.board.vertices)-1,1)),
                    legal_actions=(Action("END_TURN"),))
        self.assertTrue(has_expansion_site(v))
        self.assertIsNone(road_offer(v))
        # The same ore-for-brick exchange is viable once the recipient has no city piece.
        v = replace(v, players=tuple(replace(p,cities_left=0) if p.player_id==1 else p for p in v.players))
        self.assertIsNotNone(road_offer(v))

    def test_stock_blocking_and_affordability(self):
        v = example()
        self.assertFalse(has_expansion_site(replace(v, roads=())))
        blocked = tuple(Building(i, 1) for i in range(len(v.board.vertices)))
        self.assertIsNone(road_offer(replace(v, buildings=blocked)))
        for stat in ("settlements_left", "roads_left"):
            players = (replace(v.players[0], **{stat:0}), *v.players[1:])
            self.assertIsNone(road_offer(replace(v, players=players)))
        self.assertIsNone(road_offer(replace(v, hand=(1, 1, 1, 2, 1))))
        self.assertIsNone(road_offer(replace(v, context=replace(v.context, has_rolled=False))))
        self.assertIsNone(road_offer(replace(v, context=replace(v.context, free_roads=1))))

    def test_new_site_must_be_absent_before_road(self):
        v = example()
        road_options = [i for i, edge in enumerate(v.board.edges)
                        if i!=0 and v.board.edges[0][1] in edge]
        extension = replace(v, roads=v.roads+(Road(road_options[0],0),))
        self.assertFalse(has_expansion_site(extension))
        self.assertIsNone(road_offer(extension))


if __name__=="__main__":
    unittest.main()
