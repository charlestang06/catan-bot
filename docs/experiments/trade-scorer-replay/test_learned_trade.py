"""Synthetic checks of the learned offer candidate and recorded training split."""
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

import numpy as np
from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import (
    Action, Building, DecisionContext, Observation, PublicPlayer, ResourceBelief, TradeOffer,
)
from colonist_rl.planner.priced_trade import ProtectedPriceDecision
from colonist_rl.trades import validate_trade_offer
from learned_trade import (
    FEATURES, HERE, HumanChoiceRanker, LearnedFallbackPolicy, design, has_dev_stock,
    offer_key, rival_can_pay_safely,
)
from train_choice import Example, fit, objective


def view_fixture():
    board = BoardSpec.standard(seed=7)
    hands = ((1,0,2,0,0),(0,1,0,0,0),(0,0,0,0,2),(0,0,0,0,0))
    return Observation(0,board,RulesConfig.standard(),
        DecisionContext("PLAY_TURN",0,0,12,has_rolled=True,eligible_partners=(1,2,3)),
        tuple(PublicPlayer(i,2,sum(h),0) for i,h in enumerate(hands)),hands[0],(0,)*5,
        (Building(0,0),Building(14,1)),(),0,(Action("END_TURN"),),
        tuple(ResourceBelief(i,tuple(map(float,h)),h,h,(0.0,)*5,True) for i,h in enumerate(hands)))


class ChoiceTests(unittest.TestCase):
    def test_design_uses_unique_legal_offers_and_normalizes(self):
        v=view_fixture()
        ranker=HumanChoiceRanker((0.0,)*len(FEATURES))
        rows=ranker.rank(v)
        self.assertGreater(len(rows),3)
        self.assertAlmostEqual(sum(p for _,p in rows),1)
        self.assertEqual(len({offer_key(o) for o,_ in rows}),len(rows))
        for o,p in rows:
            self.assertTrue(validate_trade_offer(o,v,v.context))
            self.assertAlmostEqual(p,1/len(rows))
        self.assertEqual(ranker.rank(replace(v,context=replace(v.context,has_rolled=False))),[])

    def test_visible_stock_bound_handles_spent_action_cards(self):
        v=view_fixture()
        self.assertTrue(has_dev_stock(v))
        players=list(v.players)
        players[0]=replace(players[0],development_count=17,played_knights=2)
        self.assertFalse(has_dev_stock(replace(v,players=tuple(players))))
        self.assertTrue(has_dev_stock(replace(v,players=tuple(players),legal_actions=(Action("BUY_DEVELOPMENT_CARD"),))))

    def test_fallback_only_when_rival_can_pay_and_adds_build(self):
        v=view_fixture()
        offer=HumanChoiceRanker.load().fallback(v)
        self.assertIsNotNone(offer)
        self.assertEqual(offer.recipient,1)
        self.assertEqual(offer.receive,(0,1,0,0,0))
        self.assertTrue(rival_can_pay_safely(v,offer))
        self.assertFalse(rival_can_pay_safely(v,replace(offer,recipient=3)))
        # A legal bank exchange already buys the needed brick, so exclude it.
        bank=Action("MARITIME_TRADE",give=(0,0,2,0,0),receive=(0,1,0,0,0))
        self.assertIsNone(HumanChoiceRanker.load().fallback(replace(v,legal_actions=(*v.legal_actions,bank))))

    def test_same_turn_finish_and_prior_precedence(self):
        v=view_fixture()
        parent=LearnedFallbackPolicy()
        offer=parent.ranker.fallback(v)
        with patch("learned_trade.protected_priced_trade_decision",return_value=ProtectedPriceDecision(offer)):
            self.assertEqual(parent.propose(v),offer)
        with patch("learned_trade.protected_priced_trade_decision",return_value=ProtectedPriceDecision(None)):
            with patch("learned_trade.immediate_win_action",return_value=Action("BUILD_CITY",target=0)):
                self.assertIsNone(parent.propose(v))
        with patch("learned_trade.protected_priced_trade_decision",return_value=ProtectedPriceDecision(None,offer)):
            self.assertIsNone(parent.propose(v))

    def test_analytic_likelihood_gradient_and_fit_split_guard(self):
        v=view_fixture()
        offers,x=design(v)
        e=Example("fake","s2-league5-game1",True,v,offers,x,1,offers[1])
        w=np.linspace(-.1,.2,len(FEATURES))
        _,analytic,_=objective(w,[e])
        for j in range(len(w)):
            step=np.zeros(len(w)); step[j]=1e-5
            numeric=(objective(w+step,[e])[0]-objective(w-step,[e])[0])/2e-5
            self.assertAlmostEqual(analytic[j],numeric,places=7)
        with self.assertRaisesRegex(ValueError,"development"):
            fit([replace(e,game="fresh-evaluation-board")])

    def test_fit_and_evaluation_ids_disjoint(self):
        frozen=json.loads((HERE/"learned-choice.json").read_text())
        heldout=json.loads((HERE/"choice-holdout.json").read_text())
        self.assertFalse(set(frozen['development_ids']) & {r["game_id"] for r in heldout["decisions"]})
        self.assertEqual(set(heldout['all_direct']['scores']),{"conditional_logit","uniform_legal","development_size_prior"})


if __name__=="__main__":
    unittest.main()
