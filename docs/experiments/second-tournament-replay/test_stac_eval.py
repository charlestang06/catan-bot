"""Checks for wire/SQL alignment and the frozen STAC response population."""
import gzip
import json
from pathlib import Path
import unittest

from stac_join import basket, messages, paired_groups


class StacJoinTest(unittest.TestCase):
    def test_prefix_anchor_and_same_turn_mismatch(self):
        log = '\n'.join((
            't:SOCTurn:game=g|playerNumber=1',
            't:SOCGameTextMsg:game=g|nickname=Server|text=A gets 1 wood.',
            't:SOCMakeOffer:game=g|from=1|to=true,false,false,false',
            't:SOCTurn:game=g|playerNumber=2',
        ))
        states = {str(i): [None]*9+[seat] for i,seat in ((1,'1'),(2,'1'),(3,'2'))}
        actions = [['1','2','0','1','0'],['2','3','1','2','0'],['3','2','2','3','0']]
        records = list(paired_groups(messages(log),actions,states))
        self.assertEqual(records[0][2],{1:('0','1',2.0),2:('1','2',3.0)})
        self.assertNotIn(3,records[0][2])
        actions[1][1]='1'
        self.assertIsNone(list(paired_groups(messages(log),actions,states))[0][2])

    def test_reject_unresolved_and_map_resource_order(self):
        text = 'game=trade|give=clay=2|ore=0|sheep=1|wheat=0|wood=3|unknown=0'
        self.assertEqual(basket(text,'give'),(3,2,1,0,0))
        self.assertIsNone(basket(text.replace('unknown=0','unknown=1'),'give'))
        self.assertIsNone(basket(text,'get'))

    def test_scored_audit_invariants(self):
        folder=Path(__file__).resolve().parent
        summary=json.loads((folder/'stac-trade-results.json').read_text())
        with gzip.open(folder/'stac-trade-decisions.jsonl.gz','rt') as f:
            rows=[json.loads(line) for line in f]
        self.assertEqual(len({(r['game_id'],r['event_index']) for r in rows}),len(rows))
        self.assertEqual(len({g['game_id'] for g in summary['games']}),5)
        for g in summary['games']:
            self.assertEqual(g['counts']['fully_joined_turns'],g['counts']['turns'])
            # Every first offer in these games has an identifiable server echo.
            self.assertEqual(g['counts']['offer_server_echo'],g['counts']['unique_machine_offers'])
        offers=[r for r in rows if r['kind']=='offers' and r['eligible']]
        replies=[r for r in rows if r['kind']=='responses' and r['eligible']]
        self.assertEqual(len(offers),summary['direct_proposals']['eligible_direct_proposals'])
        self.assertEqual(len(replies),summary['voluntary_explicit_responses']['eligible'])
        for row in replies:
            self.assertTrue(row['explicit_response'])
            self.assertLess(row['origin_offer_line'],row['event_index'])
            self.assertEqual(row['legal_menu_size'],2)
            self.assertTrue(all(n<=h for n,h in zip(row['terms']['receive'],row['actor_hand'])))
        for row in offers:
            self.assertTrue(all(n<=h for n,h in zip(row['terms']['give'],row['actor_hand'])))
            self.assertEqual(row['origin_offer_line'],row['event_index'])
            self.assertIsNotNone(row['hand_witness'])

    def test_native_overlap_joins_are_unique_and_agree_on_the_frozen_cohort(self):
        folder=Path(__file__).resolve().parent
        proposals=json.loads((folder/'stac-native-trade-overlap.json').read_text())
        replies=json.loads((folder/'stac-native-replies.json').read_text())
        wire=proposals['input_strict_wire_proposals']
        kept=proposals['player_visible_source_complete_native_prefix']['n']
        self.assertEqual(wire,kept+sum(proposals['excluded'].values()))
        self.assertEqual(len({(r['game_id'],r['wire_line']) for r in proposals['details']}),wire)
        for r in proposals['details']:
            if r['eligible']:
                self.assertGreater(r['belief_count'],0)
        voluntary=replies['native_voluntary_negative']+replies['native_voluntary_positive']
        self.assertEqual(replies['wire_eligible_before_native_check'],voluntary+sum(replies['native_exclusions'].values()))
        self.assertEqual(replies['recipient_stats']['eligible'],voluntary)
        self.assertEqual(len({(r['game_id'],r['event_index']) for r in replies['details']}),len(replies['details']))
        self.assertTrue(all(r['source_proposer']!=r['actor'] for r in replies['details'] if r['eligible']))

if __name__=='__main__':
    unittest.main()
