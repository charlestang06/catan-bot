"""Verify real explicit STAC replies against warmed native recipient policy and exact replay menu."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import pickle
from time import perf_counter_ns

from colonist_rl.contracts import TradeOffer
from stac_eval import extract_games, metric_summary
from stac_native import evaluate, load_games
from stac_native_trade_overlap import compare, read_jsonl
from trade_eval import score_response

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=Path('docs/experiments/second-tournament-replay'))
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    src=args.source
    freeze=json.loads((src/'stac-freeze.json').read_text())
    original={r['id']:r for r in read_jsonl(src/'stac-planner-actions.jsonl.gz')}
    capture={}
    for g in freeze['games']:
        for c in read_jsonl(src/'player-views'/(g+'.jsonl.gz')):
            capture[g,c['sql_action']]=c
    wanted=defaultdict(list)
    def add(game,state,line,view,offer,accept):
        wanted[game,state].append((line,view,offer,accept))
    _,wire_rows=extract_games(freeze,on_response_view=add)
    fallback={(r['game_id'],r['event_index']):r for r in wire_rows['responses'] if r['eligible']}
    records=load_games(freeze['games'])
    detail={}
    def visit(game,idx,state,env,start,policies):
        c=capture.get((game,idx))
        if not c or int(c['before_state'])!=state or c['after_implicit_robber']:
            return
        source=lambda seat:(seat+start)%4
        convert=lambda seat:(seat-start)%4
        for line,wire,offer,accept in wanted.get((game,state),()):
            key=game,line
            if key in detail:
                raise ValueError('multiple native observations at the same raw response')
            result={'game_id':game,'event_index':line,'actor':wire.player_id,'observed_accept':accept,
                    'explicit_response':True,'eligible':False,'sql_action':idx,'before_state':state,
                    'source_proposer':offer.proposer,'strict_public_only_prefix':c['strict_public_prefix']}
            detail[key]=result
            view=env.observe()
            if source(view.player_id)!=offer.proposer or source(view.context.turn_owner)!=offer.proposer:
                result['reason']='proposer_not_active_native_seat'
                continue
            if view.context.kind not in ('PLAY_TURN','TURN') or not view.context.has_rolled or view.context.free_roads:
                result['reason']='outside_ordinary_native_offer_window'
                continue
            if not all(n<=h for n,h in zip(offer.give,view.hand)):
                result['reason']='source_proposer_hand_cannot_fund_wire_terms'
                continue
            to=convert(offer.recipient)
            # Snapshot only our live in-memory environment and policy. No corpus
            # or file-provided pickle is deserialized. No action reaches the real replay.
            ephemeral,warmed=pickle.loads(pickle.dumps((env,policies[to]),protocol=5))
            native_offer=TradeOffer(offer.offer_id,convert(offer.proposer),to,offer.give,offer.receive)
            recipient=ephemeral.offer_trade(native_offer)
            reason=compare(wire,recipient,start,incoming=True)
            if reason:
                result['reason']=reason
                continue
            fresh=score_response(recipient,game_id=game,event_index=line,observed_accept=accept,explicit_response=True)
            if not fresh['eligible']:
                result['reason']=fresh['reason']
                continue
            t=perf_counter_ns()
            action=warmed.act(recipient)
            elapsed=(perf_counter_ns()-t)/1e6
            assert action in recipient.legal_actions
            result.update(fresh,actor=source(recipient.player_id),fresh_default_accept=fresh['primary_accept'],
                          primary_accept=action.kind=='ACCEPT_TRADE',latency_ms=elapsed,
                          wire_no_history_accept=fallback[key]['primary_accept'],public_event_count=len(recipient.events),
                          belief_count=len(recipient.beliefs),actor_hand=wire.hand)
    for game in freeze['games']:
        output=evaluate(game,records[game],None,visit=visit)
        # Unmodified replay and clone injection must reach the same endpoint.
        assert (output['stop_index'],output['reason'],output['last_validated_sql_state'])==tuple(
            original[game][k] for k in ('stop_index','reason','last_validated_sql_state'))
    for (game,state),requests in wanted.items():
        for line,v,offer,answer in requests:
            detail.setdefault((game,line),dict(game_id=game,event_index=line,before_state=state,actor=v.player_id,
                      observed_accept=answer,explicit_response=True,eligible=False,reason='outside_validated_native_prefix_or_missing_exact_before_state'))
    rows=list(detail.values())
    valid=[r for r in rows if r['eligible']]
    human_positive=sum(r['observed_accept'] for r in valid)
    counts=Counter(r['reason'] for r in rows if not r['eligible'])
    output={'frozen_wire_candidates':len(wire_rows['responses']),'wire_eligible_before_native_check':len(rows),
            'wire_reply_exclusions':dict(Counter(r['reason'] for r in wire_rows['responses'] if not r['eligible'])),
            'native_exclusions':dict(counts),'native_voluntary_positive':human_positive,
            'native_voluntary_negative':len(valid)-human_positive,
            'warmed_vs_fresh_differ':sum(r['primary_accept']!=r['fresh_default_accept'] for r in valid),
            'warmed_vs_source_fallback_differ':sum(r['primary_accept']!=r['wire_no_history_accept'] for r in valid),
            'before_first_ambiguous_private_event':sum(r['strict_public_only_prefix'] for r in valid),
            'recipient_stats':metric_summary({'offers':[],'responses':rows},freeze['games'])['voluntary_explicit_responses'],
            'details':sorted(rows,key=lambda r:(r['game_id'],r['event_index']))}
    args.out.write_text(json.dumps(output,indent=2,sort_keys=True)+'\n')
    print('native explicit replies',len(valid),'of',len(rows),'retained; source positives',human_positive,'negative',len(valid)-human_positive,'exclusions',counts)
    print('warmed',output['recipient_stats']['policies']['primary_accept'],'difference from fresh',output['warmed_vs_fresh_differ'])

if __name__=='__main__':
    main()
