"""Re-score verified source proposals at congruent native observations, on the frozen models."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from dataclasses import replace
import gzip
import json
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer
from stac_eval import extract_games
from trade_eval import LEGACY, PRIMARY, score_trades, summarize_trades

def read_jsonl(path):
    with gzip.open(path,'rt') as stream:
        return [json.loads(line) for line in stream]


def compare(wire, native, start, *, incoming=False):
    source=lambda i:(i+start)%4
    if source(native.player_id)!=wire.player_id or wire.player_id!=wire.context.actor or source(native.context.turn_owner)!=wire.context.turn_owner:
        return 'acting_seat_or_owner_mismatch'
    if incoming:
        left,right=wire.context.offer,native.context.offer
        if (native.context.kind!='TRADE_RESPONSE' or left is None or right is None
                or replace(right,proposer=source(right.proposer),recipient=source(right.recipient))!=left):
            return 'wrong_native_incoming_offer'
    elif native.context.kind not in ('PLAY_TURN','TURN') or native.context.offer is not None or not native.context.has_rolled or native.context.free_roads:
        return 'not_ordinary_rolled_turn'
    if wire.hand!=native.hand or wire.development!=native.development:
        return 'actor_inventory_mismatch'
    def ports(board):
        return {(frozenset(p.vertices),p.resource,p.ratio) for p in board.ports}
    if (replace(native.board,ports=wire.board.ports)!=wire.board or ports(wire.board)!=ports(native.board)
            or wire.robber_tile!=native.robber_tile):
        return 'board_layout_or_robber_mismatch'
    if set(wire.buildings)!={replace(b,owner=source(b.owner)) for b in native.buildings} or set(wire.roads)!={replace(r,owner=source(r.owner)) for r in native.roads}:
        return 'board_piece_mismatch'
    if {p for p in wire.players}!={replace(p,player_id=source(p.player_id)) for p in native.players}:
        return 'public_player_fields_mismatch'
    if (set(wire.legal_actions)!=set(native.legal_actions) or
            (not incoming and set(wire.context.eligible_partners)!={source(p) for p in native.context.eligible_partners})):
        return 'ordinary_or_trade_menu_mismatch'
    return None


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=Path('docs/experiments/second-tournament-replay'))
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    source=args.source
    freeze=json.loads((source/'stac-freeze.json').read_text())
    frozen_records={r['id']:r for r in read_jsonl(source/'stac-planner-actions.jsonl.gz')}
    capture={}
    for game in freeze['games']:
        by_state=defaultdict(list)
        for c in read_jsonl(source/'player-views'/(game+'.jsonl.gz')):
            by_state[c['before_state']].append(c)
        capture[game]=by_state
    collected=[]
    def add(game,state,line,wire,offer):
        collected.append((game,state,line,wire,offer))
    _,rows=extract_games(freeze,add)
    wire_outputs={(r['game_id'],r['event_index']):r for r in rows['offers'] if r['eligible']}
    exclusions=Counter()
    details=[]
    scored=[]
    for game,state,line,wire,offer in collected:
        records=frozen_records[game]
        start=records['source_starting_seat']
        choices=capture[game].get(state,[])
        info={'game_id':game,'wire_line':line,'before_state':state,'start_seat':start}
        def omit(reason):
            details.append({**info,'eligible':False,'reason':reason})
            exclusions[reason]+=1
        if state>records['last_validated_sql_state'] or not choices:
            omit('outside_validated_native_prefix_or_missing_exact_before_state')
            continue
        if len(choices)!=1:
            omit('ambiguous_native_prestate')
            continue
        c=choices[0]
        if c['after_implicit_robber'] or c['source_seat']!=wire.player_id:
            omit('implicit_transition_or_source_seat_mismatch')
            continue
        v=view_from_dict(c['observation'])
        reason=compare(wire,v,start)
        if reason:
            omit(reason)
            continue
        # The action taken after the capture is never used as the human label.
        # The human's actual first directed request supplies partner and baskets.
        human=TradeOffer(offer.offer_id,(offer.proposer-start)%4,(offer.recipient-start)%4,offer.give,offer.receive)
        result=score_trades(v,game_id=game,event_index=line,observed_next_offer=human,human_action_kind='EXPLICIT_DIRECT_PROPOSAL')
        assert result['eligible']
        # Change only history/beliefs. Native seat IDs, legal actions and bank
        # stay identical, so scorer changes here have an isolated interpretation.
        bare=score_trades(replace(v,beliefs=(),events=()),game_id=game,event_index=line,observed_next_offer=human,
                          human_action_kind='EXPLICIT_DIRECT_PROPOSAL')
        assert bare['eligible']
        result['native_count_only']=bare['metrics']
        stored=next((t for t in records['trades'] if t['event_index']==c['sql_action'] and t['eligible']),None)
        if stored is None:
            omit('no_stored_policy_recommendation_at_exact_native_action')
            continue
        for key in ('primary_proposal','legacy_proposal'):
            if result[key]!=stored[key]:
                raise ValueError(f'Stored and replayed policy differ at {game}/{state}/{key}')
        wire_result=wire_outputs[game,line]
        def source_proposal(r):
            return {**r,'partner':(r['partner']+start)%4} if r else None
        details.append({**info,'eligible':True,'sql_action':c['sql_action'],'strict_public_only_prefix':c['strict_public_prefix'],
                'on_deployment_window':stored['deployment_window'],'public_event_count':len(v.events),'belief_count':len(v.beliefs),
                'human_zero_based_source_seats':wire_result['human_deal'],
                'native_v5_source_seats':source_proposal(result['primary_proposal']),
                'native_prior_source_seats':source_proposal(result['legacy_proposal']),
                'native_without_history_v5_source_seats':source_proposal(bare['primary_proposal']),
                'native_without_history_prior_source_seats':source_proposal(bare['legacy_proposal']),
                'fallback_v5_source_seats':wire_result['primary_proposal'],'fallback_prior_source_seats':wire_result['legacy_proposal']})
        result['strict_public_only_prefix']=c['strict_public_prefix']
        result['deployment_window']=stored['deployment_window']
        scored.append(result)
    def panel(part):
        summary=summarize_trades(part)
        return {'n':len(part),'games':len({r['game_id'] for r in part}),
                'native':{p:{'proposals':int(sum(r['metrics'][p]['dispatch'] for r in part)),
                            'exact':int(sum(r['metrics'][p]['executed_deal_match'] for r in part)),
                            'terms':int(sum(r['metrics'][p]['executed_terms_match'] for r in part))} for p in (PRIMARY,LEGACY)},
                'native_seating_without_beliefs_or_history':{p:{k:int(sum(r['native_count_only'][p][metric] for r in part))
                     for k,metric in [('proposals','dispatch'),('exact','executed_deal_match'),('terms','executed_terms_match')]} for p in (PRIMARY,LEGACY)},
                'fallback_on_same_rows':{p:{k:int(sum(wire_outputs[(r['game_id'],r['event_index'])]['metrics'][p][metric] for r in part))
                     for k,metric in [('proposals','dispatch'),('exact','executed_deal_match'),('terms','executed_terms_match')]} for p in (PRIMARY,LEGACY)},
                'whole_game_paired_exact_difference':summary['whole_game_paired_differences']['executed_deal_match'][LEGACY]}
    result={'input_strict_wire_proposals':len(collected),'excluded':dict(exclusions),'player_visible_source_complete_native_prefix':panel(scored),
            'before_first_ambiguous_private_event':panel([r for r in scored if r['strict_public_only_prefix']]),
            'first_proposal_window_in_turn':panel([r for r in scored if r['deployment_window']]),'details':details}
    args.out.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
    print('overlap',len(scored),'of',len(collected),exclusions)
    print(result['player_visible_source_complete_native_prefix']['native'])

if __name__=='__main__':
    main()
