"""Frozen STAC League 5 trade test. SQL and ZIP files are parsed as inert data."""
from __future__ import annotations
import argparse
from collections import Counter
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
from time import perf_counter_ns
from zipfile import ZipFile

import numpy as np
from colonist_rl.board import RulesConfig
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import Action, Building, DecisionContext, Observation, PublicPlayer, RESOURCES, Road, TradeOffer
from colonist_rl.planner.opening_portfolios import _longest_trail
from colonist_rl.settlement_sites import connectable_road_edges, connected_settlement_sites

from stac_board import decode_board
from stac_join import messages, paired_groups, basket
from trade_eval import score_response, score_trades, summarize_trades, summarize_responses

HERE=Path(__file__).resolve().parent
SOURCE=Path.cwd()/'docs/experiments/tournament-replays-2026-12-02'
sys.path.insert(0,str(SOURCE/'report/stac'))
from audit_stac import LAYOUT, RAW_PIPS, ints, raw_draft, read_copy_tables, sql_pieces, valid_draft
NATIVE_RESOURCE=(22,18,20,21,19)
HAND_FIELDS=('wood','clay','sheep','wheat','ore')
NORMAL=20
SEATS=range(4)

class Omit(Exception):
    """Unverified field or an observation outside the predeclared population."""


def require(condition,reason):
    if not condition:
        raise Omit(reason)


@lru_cache(1024)
def unpack(raw):
    return json.loads(raw.replace('{','[').replace('}',']'))


def telemetry(log):
    out={}
    for i,line in enumerate(log.splitlines(),1):
        if ':GAME-TEXT-MESSAGE:[' in line:
            payload=line.split(':GAME-TEXT-MESSAGE:[',1)[1].split('|text=',1)[0]
            f=dict(s.split('=',1) for s in payload.split('|') if '=' in s)
            if all(k in f for k in (*HAND_FIELDS,'unknown','player')):
                out[i]=(f['player'],tuple(int(f[k]) for k in HAND_FIELDS),int(f['unknown']))
    return out


def view_at(row, maps, owner, actor, turn, line, witness, counts, bought, phase, dirty, public_totals, raw_pieces, robber, offer=None, bank_undo=False):
    require(phase==NORMAL and int(row[9])==owner,'outside_verified_rolled_owner_turn')
    require(not dirty,'intervening_inventory_update_before_SQL_anchor')
    board,nodes,edges,hexes=maps
    player_data=unpack(row[13])
    own=player_data[actor]
    hand=tuple(own[i] for i in NATIVE_RESOURCE)
    require(min(hand)>=0 and own[23]==0,'unresolved_actor_hand')
    require(witness is not None,'no_independent_current_actor_hand')
    require(witness[0]==hand,'actor_wire_and_SQL_hand_disagree')
    require(25-bought==int(row[6]),'public_dev_stack_and_buy_ledger_disagree')
    require(all(c>=0 and c==p[5]-p[11]-p[16] for p,c in zip(player_data,counts)), 'public_dev_count_and_ledger_disagree')
    dev=tuple(own[i]+own[i+5] for i in (7,9,10,8))+(own[6],)
    require(sum(dev)==counts[actor] and min(dev)>=0,'unresolved_actor_own_dev_cards')
    pieces=sorted(sql_pieces(row))
    require(set(pieces)==raw_pieces and robber==int(row[4]),'public_wire_and_SQL_board_disagree')
    buildings=tuple(sorted((Building(nodes[xy],who,k) for k,xy,who in pieces if k in (1,2)),key=lambda b:b.vertex))
    roads=tuple(sorted((Road(edges[xy],who) for k,xy,who in pieces if k==0),key=lambda r:r.edge))
    players=[]
    for seat,p in enumerate(player_data):
        resources=sum(p[18:24])
        require(resources>=0 and all(n>=0 for n in p[18:24]),'negative_resource_count')
        require(public_totals[seat] is not None and public_totals[seat]==resources,'public_wire_and_SQL_hand_counts_disagree_or_unverified')
        inventory=(15-sum(r.owner==seat for r in roads),5-sum(b.owner==seat and b.level==1 for b in buildings),
                   4-sum(b.owner==seat and b.level==2 for b in buildings))
        require(tuple(p[35:38])==inventory,'piece_inventory_and_board_disagree')
        vp=sum(b.level for b in buildings if b.owner==seat)+2*(bool(p[3])+bool(p[4]))
        require(vp==p[1],'public_points_and_board_disagree')
        trail=_longest_trail(tuple(board.edges[r.edge] for r in roads if r.owner==seat),
                             frozenset(b.vertex for b in buildings if b.owner!=seat))
        players.append(PublicPlayer(seat,vp,resources,counts[seat],*inventory,trail,p[17],bool(p[4]),bool(p[3])))
    if offer is not None:
        require(all(h>=n for h,n in zip(hand,offer.receive)),'forced_or_unaffordable_response')
        legal=(Action('ACCEPT_TRADE',offer_id=offer.offer_id),Action('REJECT_TRADE',offer_id=offer.offer_id))
    else:
        require(actor==owner,'off_turn_proposal')
        require(not bank_undo,'prior_bank_trade_undo_may_be_available')
        require(row[10]=='t' or sum(own[7:11])==0,'playable_old_dev_card_may_extend_menu')
        own_vertices={b.vertex for b in buildings if b.owner==actor}
        ports={p.resource for p in board.ports if own_vertices.intersection(p.vertices)}
        require(all(n<(2 if res in ports else 3 if None in ports else 4) for n,res in zip(hand,RESOURCES)),
                'maritime_or_compound_menu_may_differ')
        possible={'BUILD_ROAD':connectable_road_edges(board,buildings,roads,actor) if own[35] else (),
                  'BUILD_SETTLEMENT':connected_settlement_sites(board,buildings,roads,actor) if own[36] else (),
                  'BUILD_CITY':tuple(b.vertex for b in buildings if b.owner==actor and b.level==1) if own[37] else (),
                  'BUY_DEVELOPMENT_CARD':(None,) if int(row[6])>0 else ()}
        legal=(Action('END_TURN'),)+tuple(Action(kind,target=t) for kind,targets in possible.items()
                if all(h>=n for h,n in zip(hand,PUBLIC_BUILD_COSTS[kind])) for t in targets)
    ctx=DecisionContext('TRADE_RESPONSE' if offer else 'PLAY_TURN',actor,owner,line,turn,True,row[10]=='t',offer,
                        tuple(i for i in SEATS if i!=actor) if offer is None else ())
    return Observation(actor,board,RulesConfig.standard(),ctx,tuple(players),hand,dev,buildings,roads,
                       hexes[int(row[4])],legal)


def run_game(name,log,states,actions,key,sql_id,on_proposal_view=None,on_response_view=None):
    maps=decode_board(*key,numbers='dice')
    wire=messages(log)
    draft=raw_draft([(k,p) for _,k,_,p in wire])
    require(valid_draft(draft) and len(draft)==16,'raw_setup_verification_failed')
    sql_draft=[]
    for _,k,prev,nxt,_ in sorted(actions,key=lambda a:int(a[0])):
        if prev in states and int(states[prev][5]) in (5,6,10,11) and round(float(k),1) in (4.1,4.2):
            piece,=sql_pieces(states[nxt])-sql_pieces(states[prev])
            sql_draft.append((piece[2],piece[0],piece[1]))
    require(draft==sql_draft,'raw_and_SQL_setup_disagree')
    groups=list(paired_groups(wire,actions,states))
    status=Counter()
    before={}
    for ti,g,matched in groups:
        if matched is not None:
            before.update(matched)
    status.update({'turns':len(groups),'fully_joined_turns':sum(m is not None for _,_,m in groups)})
    require(len(groups)==status['fully_joined_turns'],'cannot_align_complete_game')
    sockets={l:(k,f,p) for l,k,f,p in wire}
    chats=telemetry(log)
    actor_seats={}
    public_totals=[None]*4
    raw_pieces=set()
    robber=None
    recent_deltas=[]
    witness={}
    sets={}
    active={}
    prelast=None
    last=None
    awaiting_response_echo=None
    dev=[0]*4
    bought=0
    phase=None
    owner=None
    turn=-1
    row=None
    dirty=False
    bank_undo=False
    scored={'offers':[],'responses':[]}
    excluded={'offers':Counter(),'responses':Counter()}
    def record(role,speaker,line,terms,reason=None,accept=None,origin=None):
        record={'game_id':name,'event_index':line,'actor':speaker,'turn':turn,'state_id':int(row[0]) if row else None,
                'origin_offer_line':origin}
        try:
            if reason:raise Omit(reason)
            require(row is not None,'missing_SQL_prefix')
            is_response=role=='responses'
            view=view_at(row,maps,owner,speaker,turn,line,witness.get(speaker),dev,bought,phase,dirty,public_totals,raw_pieces,robber,
                         terms if is_response else None,bank_undo)
            if is_response:
                start=perf_counter_ns()
                result=score_response(view,game_id=name,event_index=line,observed_accept=accept,explicit_response=True)
                result['latency_ms']=(perf_counter_ns()-start)/1e6
            else:
                result=score_trades(view,game_id=name,event_index=line,observed_next_offer=terms,human_action_kind='EXPLICIT_DIRECT_PROPOSAL')
            require(result['eligible'],result.get('reason'))
            if on_proposal_view is not None and not is_response:
                on_proposal_view(name,int(row[0]),line,view,terms)
            if on_response_view is not None and is_response:
                on_response_view(name,int(row[0]),line,view,terms,accept)
            record.update(result,actor_hand=list(view.hand),hand_witness=witness[speaker][1],legal_menu_size=len(view.legal_actions),
                          terms={'from':terms.proposer,'to':terms.recipient,'give':terms.give,'receive':terms.receive})
        except Omit as x:
            reason=str(x)
            record.update(eligible=False,reason=reason)
            excluded[role][reason]+=1
        if role=='responses':
            record.update(explicit_response=True,observed_accept=accept)
        scored[role].append(record)

    for line in sorted(sockets.keys()|chats.keys()):
        if line in chats:
            nick,h,unknown=chats[line]
            if not unknown and nick in actor_seats:
                witness[actor_seats[nick]]=(h,'most_recent_own_chat')
            continue
        k,f,p=sockets[line]
        prev2,prev=prelast,last
        prelast,last=last,(line,k,f,p)
        if k=='SOCSitDown' and f.get('nickname')!='dummy':
            actor_seats[f['nickname']]=int(f['playerNumber'])
        if k=='SOCTurn':
            turn+=1;owner=int(f['playerNumber']);active.clear();awaiting_response_echo=None;bank_undo=False
            phase=None
        if k=='SOCGameState':phase=int(f['state'])
        if k=='SOCBoardLayout':
            robber=int(f['robberHex'],16)
        if k=='SOCMoveRobber':
            robber=int(f['coord'],16)
        if k=='SOCResourceCount':
            seat=int(f['playerNumber']);count=int(f['count'])
            public_totals[seat]=count
            recent=sets.pop(seat,None)
            if recent is not None and set(recent)=={1,2,3,4,5} and sum(recent.values())==count:
                witness[seat]=(tuple(recent[i] for i in (5,1,3,4,2)),'complete_actor_resource_SET_and_total')
        if k=='SOCPlayerElement' and int(f['elementType']) in range(1,7):
            seat=int(f['playerNum']);elem=int(f['elementType']);kind=int(f['actionType'])
            if kind!=100:
                # Typed deltas charged to the acting player are known to that
                # player. Discard the trace on unknown or inconsistent updates.
                # A resource update with masked identity can duplicate a typed
                # message. Wait for the next public total before using that seat.
                recent_deltas.append((seat,elem,kind,int(f['value']),public_totals[seat]))
                if elem==6 or kind not in (101,102):
                    public_totals[seat]=None
                elif public_totals[seat] is not None:
                    public_totals[seat]+=(1 if kind==101 else -1)*int(f['value'])
                prior=witness.pop(seat,None)
                if prior is not None and elem<=5 and kind in (101,102):
                    values=list(prior[0])
                    values[(5,1,3,4,2).index(elem)]+=(1 if kind==101 else -1)*int(f['value'])
                    if min(values)>=0:
                        witness[seat]=(tuple(values),'actor_resource_trace_from_chat_or_SET')
                sets.pop(seat,None)
                dirty=True
            elif elem==1:
                sets[seat]={1:int(f['value'])}
            elif seat in sets:
                sets[seat][elem]=int(f['value'])
                if len(sets[seat])==6 and sets[seat][6]==0:
                    witness[seat]=(tuple(sets[seat][i] for i in (5,1,3,4,2)),'complete_actor_resource_SET')
                    sets.pop(seat,None)
        if line in before:
            _,nxt,typ=before[line]
            row=states[nxt]
            dirty=False
            if typ==6 and f.get('nickname')=='Server':
                # One steal is delivered to both participants with typed
                # updates and to observers masked. Reconstruct the public
                # one-card transfer only after the source names the two seats.
                public_steal=re.fullmatch(r'(.+) stole a resource from (.+?)[.]?',f.get('text',''))
                if public_steal and len(recent_deltas)>=6:
                    receiver=actor_seats.get(public_steal[1])
                    giver=actor_seats.get(public_steal[2])
                    last_six=recent_deltas[-6:]
                    shape=[(s,d,n) for s,e,d,n,prev_count in last_six]
                    expected=[(receiver,101,1),(giver,102,1)]*3
                    if shape==expected and [d[1] for d in last_six[-2:]]==[6,6]:
                        for delta,sign in zip(last_six[:2],(1,-1)):
                            seat,_,_,_,prior_count=delta
                            if prior_count is not None:public_totals[seat]=prior_count+sign
            recent_deltas.clear()
            if k=='SOCPutPiece':
                kind,coord,seat=int(f['pieceType']),int(f['coord'],16),int(f['playerNumber'])
                if kind==2:
                    raw_pieces.remove((1,coord,seat))
                raw_pieces.add((kind,coord,seat))
            if typ==8:
                dev[owner]+=1;bought+=1
            if typ in (9.1,9.2,9.3,9.4):dev[owner]-=1
            if typ==1 and any(t in f.get('text','') for t in ('the bank','a port','a harbor','a harbour','the port')):
                bank_undo=True
        if k=='SOCClearOffer':
            who=int(f['playerNumber'])
            if who==-1:active.clear()
            else:active.pop(who,None)
        if k=='SOCMakeOffer':
            who=int(f['from']);tos=tuple(i for i,v in enumerate(f['to'].split(',')) if v=='true')
            give,receive=basket(p,'give'),basket(p,'get')
            terms=(tos,give,receive)
            # The first request is followed by a server announcement and the
            # exact echoed offer. A later identical user reissue is a fresh request.
            if prev and prev2 and prev2[1]=='SOCMakeOffer' and prev2[3]==p and prev[1]=='SOCGameTextMsg' and prev[2].get('nickname')=='Server' and 'made an offer' in prev[2].get('text',''):
                status['offer_server_echo']+=1;continue
            active[who]=(line,terms,set())
            status['unique_machine_offers']+=1
            if len(tos)!=1 or who in tos:
                reason='broadcast_or_ambiguous_target'
            elif who!=owner:
                reason='off_turn_proposal'
            elif any(ex[1][0] and who in ex[1][0] for a,ex in active.items() if a!=who):
                reason='counter_or_competing_live_offer'
            elif not give or not receive or not sum(give) or not sum(receive) or any(x and y for x,y in zip(give,receive)):
                reason='unsupported_offer_basket'
            else:reason=None
            offer=None if reason else TradeOffer(f'wire-{line}',who,tos[0],give,receive)
            record('offers',who,line,offer,reason,origin=line)
        if k in ('SOCAcceptOffer','SOCRejectOffer'):
            accept=k=='SOCAcceptOffer'
            who=int(f['accepting'] if accept else f['playerNumber'])
            key_resp=(k,who,int(f['offering']) if accept else None)
            hits=[(sender,entry) for sender,entry in active.items() if who in entry[1][0]
                  and (not accept or sender==int(f['offering']))]
            # Both request and server echo are broadcast by the recorder. An
            # intervening transfer may already have cleared the offer at echo time.
            if awaiting_response_echo==key_resp and ((accept and not hits) or
                    (not accept and prev and prev[1]==k and prev[3]==p)):
                status['response_server_echo']+=1
                awaiting_response_echo=None
                continue
            awaiting_response_echo=key_resp
            if len(hits)==1 and who in hits[0][1][2]:
                status['repeated_response_same_actor_and_offer']+=1
                continue
            reason=None;origin=None;offer=None
            if len(hits)!=1:
                reason='ambiguous_or_missing_live_offer'
            else:
                sender,(origin,(tos,give,receive),answered)=hits[0]
                answered.add(who)
                if sender!=owner:reason='off_turn_offer_origin'
                elif len(tos)!=1:reason='broadcast_recipient_ui_differs'
                elif not give or not receive or not sum(give) or not sum(receive):reason='unsupported_offer_basket'
                else:offer=TradeOffer(f'wire-{origin}',sender,who,give,receive)
            status['explicit_unique_accepts' if accept else 'explicit_unique_rejects']+=1
            record('responses',who,line,offer,reason,accept,origin)
    return {'game_id':name,'sql_id':int(sql_id),'counts':dict(status),'excluded':excluded},scored


def metric_summary(scored,all_ids):
    p=summarize_trades(scored['offers'])
    r=summarize_responses(scored['responses'])['explicit_replies']
    for policy,m in p['policies'].items():
        for k in list(m):
            if k in ('next_is_deal_among_dispatched','next_event_binary_agreement','abstain_when_next_is_ordinary','dispatch_when_next_is_deal'):
                del m[k]
    comparison=p['whole_game_paired_differences']['executed_deal_match']
    proposal={'input_unique_machine_offers':p['input_rows'],'eligible_direct_proposals':p['eligible_rows'],'games':p['eligible_games'],
              'excluded':p['excluded_reasons'],'policies':p['policies'],'whole_game_paired_exact_match_differences':comparison}
    proposal=json.loads(json.dumps(proposal).replace('executed_deal_match','direct_proposal_match').replace('executed_terms_match','direct_terms_match').replace('executed_partner_match','direct_partner_match'))
    valid=[x for x in scored['responses'] if x['eligible']]
    rng=np.random.default_rng(198724921)
    draws=rng.integers(len(all_ids),size=(2000,len(all_ids)))
    def safe(xs):
        return None if not len(xs) else [float(x) for x in np.quantile(xs,[.025,.975])]
    for pol,m in r['policies'].items():
        conf=Counter(('TP' if v[pol] else 'FN') if v['observed_accept'] else ('FP' if v[pol] else 'TN') for v in valid)
        m['confusion']={k:conf[k] for k in ('TP','FN','FP','TN')}
        m['balanced_accuracy']=None if not(conf['TP']+conf['FN'] and conf['TN']+conf['FP']) else (conf['TP']/(conf['TP']+conf['FN'])+conf['TN']/(conf['TN']+conf['FP']))/2
        d=np.array([sum((v['primary_accept']==v['observed_accept'])-(v[pol]==v['observed_accept']) for v in valid if v['game_id']==g) for g in all_ids])
        n=np.array([sum(v['game_id']==g for v in valid) for g in all_ids]);ns=n[draws].sum(axis=1)
        m['primary_minus_reference_agreement']=float(d.sum()/n.sum()) if n.sum() else None
        m['paired_game_ci95']=safe(d[draws].sum(axis=1)[ns>0]/ns[ns>0]) if (n>0).sum()>=2 else None
    timings=[v['latency_ms'] for v in valid]
    r['latency_ms']={'n':len(timings),'median':float(np.median(timings)) if timings else None,'p95':float(np.quantile(timings,.95)) if timings else None}
    return {'direct_proposals':proposal,'voluntary_explicit_responses':r}


def extract_games(freeze,on_proposal_view=None,on_response_view=None):
    data=SOURCE/'data'
    sql=data/'stac-human.sql';archive=data/'stac-situated-2018-05-04.zip'
    assert hashlib.sha256(sql.read_bytes()).hexdigest()==freeze['sql_sha256']
    assert hashlib.sha256(archive.read_bytes()).hexdigest()==freeze['zip_sha256']
    source_tar=Path.cwd()/'docs/experiments/second-tournament-replay/policy-source.tar.gz'
    assert hashlib.sha256(source_tar.read_bytes()).hexdigest()==freeze['policy_source_sha256']
    tables=read_copy_tables(sql)
    by_board={}
    for game in tables['games']:
        row=tables['obsgamestates_'+game[0]][0]
        key=ints(row[2]),ints(row[3])
        assert key not in by_board
        by_board[key]=game[0]
    all_rows={'offers':[],'responses':[]};games=[]
    with ZipFile(archive) as z:
        paths={PurePosixPath(k).parts[4]:k for k in z.namelist() if k.endswith('.soclog')}
        for name in freeze['games']:
            log=z.read(paths[name]).decode(errors='replace')
            layouts=[LAYOUT.search(p).groups() for _,k,_,p in messages(log) if k=='SOCBoardLayout']
            keys={(ints(h),tuple(RAW_PIPS[i] for i in ints(n))) for h,n in layouts}
            assert len(keys)==1
            key=keys.pop();db=by_board[key]
            states={r[0]:r for r in tables['obsgamestates_'+db]}
            g,rows=run_game(name,log,states,tables['gameactions_'+db],key,db,on_proposal_view,on_response_view)
            games.append(g)
            for k,v in rows.items():all_rows[k].extend(v)
    return games,all_rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--freeze',type=Path,default=HERE/'stac-freeze.json')
    args=parser.parse_args()
    freeze=json.loads(args.freeze.read_text())
    games,all_rows=extract_games(freeze)
    report={'freeze_sha256':hashlib.sha256(args.freeze.read_bytes()).hexdigest(),'games':games,
            **metric_summary(all_rows,freeze['games'])}
    args.out.mkdir(exist_ok=True,parents=True)
    (args.out/'stac-trade-results.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    with gzip.GzipFile(filename=str(args.out/'stac-trade-decisions.jsonl.gz'),mode='wb',mtime=0) as file:
        for kind,rs in all_rows.items():
            for r in rs:file.write((json.dumps({'kind':kind,**r},separators=(',',':'))+'\n').encode())
    print('wrote',args.out,'proposals',report['direct_proposals']['eligible_direct_proposals'],'replies',report['voluntary_explicit_responses']['eligible'])

if __name__=='__main__':
    main()
