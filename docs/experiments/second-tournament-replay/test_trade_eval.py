"""Synthetic decision tests. No external tournament states are used here."""
import unittest
from dataclasses import replace

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import Action, Building, DecisionContext, Observation, PublicPlayer, ResourceBelief, Road, TradeOffer
from colonist_rl.planner.policy import PlannerPolicy
from trade_eval import PRIMARY, UNIFORM, NO_OFFER, score_response, score_trades, summarize_trades, summarize_responses


def synthetic_view():
    # Publicly known toy inventories make this city-funding offer reproducible.
    board=BoardSpec.standard(seed=7)
    edges=[i for i,e in enumerate(board.edges) if min(e)>=35]
    hands=((1,0,0,2,2),(0,1,1,0,1),(0,1,1,1,1),(0,0,0,0,0))
    players=tuple(PublicPlayer(i,9 if i==2 else 2,sum(h),0) for i,h in enumerate(hands))
    return Observation(0,board,RulesConfig.standard(),DecisionContext('PLAY_TURN',0,0,24,has_rolled=True,eligible_partners=(1,2,3)),
                       players,hands[0],(0,)*5,(Building(0,0),),(Road(edges[0],1),Road(edges[-1],2)),0,
                       (Action('END_TURN'),),tuple(ResourceBelief(i,h,h,h,(0,)*5,True) for i,h in enumerate(hands) if i))


class TradeReplayTest(unittest.TestCase):
    def test_observed_terms_and_nontrade_are_scored_separately(self):
        view=synthetic_view()
        offer=PlannerPolicy().propose(view)
        self.assertIsNotNone(offer)
        hit=score_trades(view,game_id='a',event_index=3,observed_next_offer=offer)
        self.assertEqual(hit['metrics'][PRIMARY]['executed_deal_match'],1)
        self.assertAlmostEqual(hit['metrics'][UNIFORM]['executed_deal_match'],1/hit['uniform_domain_size'])
        no=score_trades(view,game_id='b',event_index=4,human_action_kind='END_TURN')
        self.assertIsNone(no['metrics'][PRIMARY]['executed_deal_match'])
        self.assertEqual(no['metrics'][PRIMARY]['next_event_agreement'],0)
        metrics=summarize_trades([hit,no],n_bootstrap=50)
        self.assertEqual(metrics['policies'][NO_OFFER]['next_event_binary_agreement'],0.5)
        self.assertIsNone(metrics['whole_game_paired_differences']['executed_deal_match'][UNIFORM]['bootstrap_ci95'])
        with self.assertRaises(ValueError):
            summarize_trades([hit,hit])

    def test_filter_wrong_hand_and_retain_deal_outside_price_family(self):
        view=synthetic_view()
        # A historically completed X-for-two can be legal while the frozen model only asks for one.
        offer=TradeOffer('completed',0,1,(1,0,0,0,0),(0,1,1,0,0))
        valid=score_trades(view,game_id='a',event_index=2,observed_next_offer=offer)
        self.assertTrue(valid['eligible'])
        self.assertFalse(valid['human_deal_in_domain'])
        wrong=score_trades(view,game_id='a',event_index=3,observed_next_offer=replace(offer,give=(2,0,0,0,0)))
        self.assertEqual(wrong['reason'],'completed_deal_unaffordable_from_verified_hand')
        pre=score_trades(replace(view,context=replace(view.context,has_rolled=False)),game_id='a',event_index=4)
        self.assertEqual(pre['reason'],'outside_rolled_own_turn')
        self.assertEqual(summarize_trades([],n_bootstrap=30)['eligible_rows'],0)

    def test_explicit_and_counterfactual_response_labels(self):
        view=synthetic_view()
        # Player one would receive wood and give ore. Independent legal accept/reject menu.
        offer=TradeOffer('r',0,1,(1,0,0,0,0),(0,0,0,0,1))
        ctx=replace(view.context,kind='TRADE_RESPONSE',actor=1,offer=offer)
        view=replace(view,player_id=1,context=ctx,hand=(0,1,1,0,1),beliefs=(),
                     legal_actions=(Action('ACCEPT_TRADE',offer_id='r'),Action('REJECT_TRADE',offer_id='r')))
        result=score_response(view,game_id='s',event_index=4,observed_accept=True,explicit_response=False)
        self.assertTrue(result['eligible'])
        self.assertFalse(result['explicit_response'])
        with self.assertRaises(ValueError):
            score_response(view,game_id='s',event_index=4,observed_accept=False,explicit_response=False)
        forced=score_response(replace(view,legal_actions=view.legal_actions[1:]),game_id='s',event_index=4,
                              observed_accept=False,explicit_response=True)
        self.assertFalse(forced['eligible'])
        summary=summarize_responses([result])
        self.assertNotIn('agreement',summary['completed_deal_prompts']['policies']['primary_accept'])
        self.assertEqual(summary['explicit_replies']['eligible'],0)


if __name__=='__main__':
    unittest.main()
