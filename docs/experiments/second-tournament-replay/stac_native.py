"""Run the frozen planner through chronologically validated STAC league states."""
from __future__ import annotations
import argparse
import gzip
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter
from copy import deepcopy
from functools import lru_cache
from pathlib import Path, PurePosixPath
from unittest.mock import patch

from native_replay import HERE, PrefixEnd, Trial
from trade_eval import score_trades
from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.contracts import Action, DEVELOPMENT_CARDS, RESOURCES, TradeOffer

SOURCE = HERE.parent/'tournament-replays-2026-12-02'
sys.path.insert(0,str(SOURCE/'report/stac'))
from audit_stac import (LAYOUT, RAW_PIPS, ZIP_SHA, SQL_SHA, ints, read_copy_tables,
                        sql_pieces, raw_draft, EVENT, valid_draft)
LEAGUE = [f's2-league5-game{i}' for i in range(1,6)]
DEV = 's1-league1-game3'


def load_games(wanted):
    files = [(SOURCE/'data/stac-human.sql',SQL_SHA),(SOURCE/'data/stac-situated-2018-05-04.zip',ZIP_SHA)]
    for p,digest in files:
        assert hashlib.sha256(p.read_bytes()).hexdigest()==digest
    tables=read_copy_tables(files[0][0])
    index={}
    for game in tables['games']:
        row=tables['obsgamestates_'+game[0]][0]
        key=(ints(row[2]),ints(row[3]))
        assert key not in index
        index[key]=game[0]
    result={}
    with zipfile.ZipFile(files[1][0]) as z:
        for path in sorted(n for n in z.namelist() if n.endswith('.soclog')):
            name=PurePosixPath(path).parts[4]
            if name not in wanted:
                continue
            wire=[m.groups() for line in z.read(path).decode(errors='replace').splitlines() if (m:=EVENT.search(line))]
            layouts=[LAYOUT.search(v).groups() for k,v in wire if k=='SOCBoardLayout']
            keys={(ints(h),tuple(RAW_PIPS[i] for i in ints(n))) for h,n in layouts}
            assert len(keys)==1 and name not in result
            key=keys.pop()
            db=index[key]
            states={int(r[0]):r for r in tables['obsgamestates_'+db]}
            actions=sorted([(int(i),round(float(k),1),int(b),int(a)) for i,k,b,a,_ in tables['gameactions_'+db]])
            draft=raw_draft(wire)
            assert len(draft)==16 and valid_draft(draft)
            rolls=[]
            scope=None
            for event,value in wire:
                if event=='SOCDiceResult':
                    scope={'total':int(value.rsplit('=',1)[1]),'moves':[]}
                    rolls.append(scope)
                elif event=='SOCTurn':
                    scope=None
                elif event=='SOCMoveRobber' and scope is not None:
                    who,where=re.search(r'playerNumber=(\d+)\|coord=([0-9a-fA-F]+)',value).groups()
                    move=(int(who),int(where,16))
                    if not scope['moves'] or scope['moves'][-1]!=move:
                        scope['moves'].append(move)
            result[name]=(key,states,actions,draft,rolls)
    assert set(result)==set(wanted)
    return result


@lru_cache(maxsize=256)
def decode_players(raw):
    return tuple(tuple(p) for p in json.loads(raw.replace('{','[').replace('}',']')))


def hand(p):
    if p[23]!=0:
        raise PrefixEnd('unresolved resource identity')
    return tuple(p[i] for i in (22,18,20,21,19))


def devs(p):
    return tuple(p[i]+p[i+5] for i in (7,9,10,8))+(p[6],)


def summary_table(game):
    key,states,actions,draft,_=game
    for i,k,b,a in actions[:60]:
        r=states.get(a)
        if not r: continue
        print(i,k,b,a,'seat',r[9],'state',r[5],'dice',r[7], 'hands',[sum(hand(x)) for x in decode_players(r[13])], 'pieces',len(sql_pieces(r)))


if __name__=='__main__' and '--inspect-dev' in sys.argv:
    summary_table(load_games([DEV])[DEV])


def single_value(vector):
    return vector.index(1) if sum(vector)==1 and min(vector)>=0 else None


def check(condition, message):
    if not condition:
        raise PrefixEnd(message)


def evaluate(game_id, record, root_dir, capture=None, visit=None, *, declared_monopolies=None):
    from stac_board import decode_board
    from continuations import layout_hash
    (hexes,numbers), states, actions, wire_draft, wire_rolls=record
    public,nodes,edges,tiles=decode_board(hexes,numbers,numbers='dice')
    t=Trial(game_id,public,layout_hash(public),root_dir)
    env=t.env
    start=wire_draft[0][0]
    native=lambda soc:(soc-start)%4
    sql=lambda seat:(seat+start)%4
    strict_end=None
    def private(idx,why):
        nonlocal strict_end
        if strict_end is None:
            strict_end=(idx,why)
    def accounts(row):
        return tuple(decode_players(row[13])[sql(i)] for i in range(4))
    def compare_state(row, *, actor=True):
        v=env.observe()
        p=accounts(row)
        if actor:
            check(v.player_id==native(int(row[9])),'recorded acting seat mismatch')
        check(tiles[int(row[4])]==v.robber_tile, 'robber position mismatch')
        pieces={(1 if b.level==1 else 2,b.vertex,b.owner) for b in v.buildings}|{(0,r.edge,r.owner) for r in v.roads}
        check(pieces=={(kind,(edges if kind==0 else nodes)[xy],native(who)) for kind,xy,who in sql_pieces(row)},
              'source/native board pieces mismatch')
        for i,pp in enumerate(v.players):
            check(env._hand(i)==hand(p[i]),'source/native resource hand mismatch')
            check(pp.victory_points==p[i][1] and pp.played_knights==p[i][17] and
                  (pp.has_largest_army,pp.has_longest_road)==(bool(p[i][3]),bool(p[i][4])),
                  'source/native public points or awards mismatch')
            check((pp.roads_left,pp.settlements_left,pp.cities_left)==tuple(p[i][35:38]),'piece inventory mismatch')
            check(pp.development_count==p[i][5]-p[i][11]-p[i][16],'physical development count mismatch')
        check(v.hand==hand(p[v.player_id]) and v.development==devs(p[v.player_id]), 'acting private inventory mismatch')
        check(len(env.game.state.development_listdeck)==int(row[6]), 'public development stack mismatch')

    z=0
    normalized=Counter()
    rolls_seen=0
    cursor=0
    idx=0
    last_validated_id=None
    try:
        while cursor<len(actions):
            idx,k,bid,aid=actions[cursor]
            cursor+=1
            b=states.get(bid)
            if b is None and k==2 and z==0:
                continue
            if b is None:
                raise PrefixEnd('unresolved SQL before-state link')
            after=states.get(aid)
            check(after is not None,'missing SQL after-state link')
            if k==2 and (z<16 or int(b[5]) in (5,6,10,11)):
                continue
            if k==10:
                break
            # The publisher sometimes repeats a seven as type=ROLL while
            # collecting discards, before separately flushing the last response.
            discard_marker=(k==3 and int(b[7])==int(after[7])==7 and
                            int(b[5])==15 and int(after[5])==50 and
                            any(a.kind=='DISCARD_RESOURCE' for a in env.observe().legal_actions))
            if discard_marker or k==7:
                k=7
                while cursor<len(actions) and actions[cursor][1]==7 and actions[cursor][2]==int(after[0]):
                    after=states[actions[cursor][3]]
                    cursor+=1
                normalized['unordered_discard_groups']+=1
            compare_state(b,actor=k!=7)
            v=env.observe()
            # Some end-turn rows contain a public, victimless robber move.
            # A separately dated wire message and unchanged hands must agree.
            if k==2 and v.context.kind=='MOVE_ROBBER' and b[4]!=after[4] and rolls_seen:
                who,where=int(b[9]),int(after[4])
                last_moves=wire_rolls[rolls_seen-1]['moves']
                check(last_moves and last_moves[-1]==(who,where),'missing wire confirmation of end-turn robber move')
                check(all(hand(po)==hand(pn) for po,pn in zip(accounts(b),accounts(after))),
                      'concealed transfer during implicit move')
                opts=[a for a in v.legal_actions if a.kind=='MOVE_ROBBER' and a.target==tiles[where]]
                check(len(opts)==1 and opts[0].partner is None,'unexpected victim in merged robber action')
                t.policies[v.player_id].act(v)
                env.step(opts[0])
                normalized['wire_recovered_victimless_robber_before_end']+=1
                v=env.observe()
            if visit is not None:
                visit(game_id,idx,bid,env,start,t.policies)
            if capture is not None:
                print(json.dumps(dict(game_id=game_id, sql_action=idx, before_state=bid,
                      source_seat=sql(v.player_id), after_implicit_robber=bool(k==2 and b[4]!=after[4]),
                      strict_public_prefix=strict_end is None,
                      observation=observation_to_dict(v)),separators=(',',':')),file=capture)
            actor=v.player_id
            pe=accounts(b)
            post=accounts(after)
            delta=lambda i:tuple(n-o for o,n in zip(hand(pe[i]),hand(post[i])))
            if k in (4.1,4.2,4.3):
                added=sql_pieces(after)-sql_pieces(b)
                check(len(added)==1,'ambiguous changed piece')
                piece,xy,seat=next(iter(added))
                check(piece=={4.1:0,4.2:1,4.3:2}[k] and native(seat)==actor, 'actor or piece type mismatch')
                a=Action(('BUILD_ROAD','BUILD_SETTLEMENT','BUILD_CITY')[piece], target=(edges if piece==0 else nodes)[xy])
                if z<16:
                    check(wire_draft[z]==(seat,piece,xy),'raw/SQL setup ordering mismatch')
                    t.score(idx,a,'setup','raw_coordinate_and_SQL_piece_diff','first_settlement' if z==0 else None)
                    z+=1
                else:
                    t.score(idx,a,'free_road' if v.context.free_roads else 'normal','SQL_piece_diff',
                            None if v.context.free_roads else 'first_paid_build')
                env.step(a)
            elif k==3:
                total=int(after[7])
                check(2<=total<=12 and rolls_seen<len(wire_rolls) and wire_rolls[rolls_seen]['total']==total,
                      'wire/SQL public dice mismatch')
                rolls_seen+=1
                a=Action('ROLL')
                t.score(idx,a,'chance','public_dice_sum')
                die=max(1,total-6)
                with patch('catanatron.apply_action.roll_dice',return_value=(die,total-die)):
                    env.step(a)
            elif k==2:
                a=Action('END_TURN')
                t.score(idx,a,'normal','public_transition_to_next_turn')
                env.step(a)
            elif k==1:
                d=delta(actor)
                give,receive=tuple(max(0,-x) for x in d),tuple(max(0,x) for x in d)
                check(any(give) and any(receive),'trade baskets not determined by hand change')
                others=[i for i in range(4) if i!=actor and any(delta(i))]
                if not others:
                    a=Action('MARITIME_TRADE',give=give,receive=receive)
                    if a in v.legal_actions:
                        t.score(idx,a,'normal','SQL_single_party_transfer')
                        env.step(a)
                    else:
                        n=sum(receive)
                        # A single outgoing resource at a common port rate fixes the
                        # unordered multisets. No intermediate choice reaches a policy.
                        check(n>1 and sum(bool(v) for v in give)==1,'compound bank rate ambiguous')
                        parts=[]
                        for resource,count in enumerate(receive):
                            if count:
                                matched=[x for x in v.legal_actions if x.kind=='MARITIME_TRADE' and
                                    x.receive[resource]==1 and tuple(n*y for y in x.give)==give]
                                check(len(matched)==1,'compound bank rate incompatible with native menu')
                                parts.extend([matched[0]]*count)
                        tr=score_trades(v,game_id=game_id,event_index=idx,human_action_kind='COMPOUND_MARITIME_TRADE')
                        if tr['eligible']:
                            token=(v.context.turn_number,actor)
                            tr['deployment_window']=token not in t.windows
                            t.windows.add(token)
                            t.trades.append(tr)
                        t.policies[actor].act(v)
                        before_hands=[env._hand(i) for i in range(4)]
                        ledger,events,version=deepcopy((env._ledgers,env._events,env.version))
                        for part in parts:
                            check(part in env.observe().legal_actions,'compound bank exchange not affordable')
                            env.step(part)
                        env._ledgers,env._events,env.version=ledger,events,version+1
                        env._observations.clear()
                        env._record_known_changes(before_hands,'MARITIME_TRADE',actor)
                        normalized['atomic_compound_bank_exchanges']+=1
                else:
                    check(len(others)==1 and tuple(-x for x in d)==delta(others[0]),'nonconserving domestic trade')
                    offer=TradeOffer(f'stac-{idx}',actor,others[0],give,receive)
                    t.score(idx,offer,'normal','SQL_conserving_two_party_transfer','first_domestic_trade')
            elif k==8:
                a=Action('BUY_DEVELOPMENT_CARD')
                t.score(idx,a,'normal','public_purchase','first_paid_build')
                private(idx,'development draw')
                d=tuple(n-o for o,n in zip(devs(pe[actor]),devs(post[actor])))
                card=single_value(d)
                check(card is not None,'private development draw not identified')
                deck=env.game.state.development_listdeck
                label=DEVELOPMENT_CARDS[card]
                check(label in deck,'unavailable historical development card')
                deck.remove(label)
                deck.append(label)
                env.step(a)
            elif k in (5,6):
                # The database can emit the destination and transfer as successive
                # records. The engine combines both choices into one robber action.
                target=tiles[int(after[4])]
                if k==5 and cursor<len(actions) and actions[cursor][1]==6 and actions[cursor][2]==aid:
                    follow=actions[cursor]
                    after=states[follow[3]]
                    cursor+=1
                    post=accounts(after)
                losses=[i for i in range(4) if i!=actor and any(delta(i))]
                check(len(losses)<=1, 'robber victim ambiguous')
                victim=losses[0] if losses else None
                a=Action('MOVE_ROBBER',target=target,partner=victim)
                t.score(idx,a,'robber','SQL_destination_and_transfer')
                if victim is not None:
                    check(delta(actor)==tuple(-v for v in delta(victim)),'nonconserving steal')
                    card=single_value(delta(actor))
                    check(card is not None,'unresolved stolen card')
                    if sum(bool(n) for n in hand(pe[victim]))>1:
                        private(idx,'theft with several possible cards')
                    with patch('catanatron.apply_action.player_deck_random_select',return_value=RESOURCES[card]):
                        env.step(a)
                else:
                    env.step(a)
            elif k==7:
                # No ordered sequence is recorded inside the discard. Apply as
                # an unordered referee outcome, without scoring invented choices.
                private(idx,'bundled private discard')
                losses={i:[max(0,-x) for x in delta(i)] for i in range(4)}
                while env.observe().context.kind=='DISCARD' or any(a.kind=='DISCARD_RESOURCE' for a in env.observe().legal_actions):
                    who=env.current_player
                    check(any(losses[who]),'next discarder lacks matching source transfer')
                    card=next(i for i,n in enumerate(losses[who]) if n)
                    a=Action('DISCARD_RESOURCE',resource=RESOURCES[card])
                    check(a in env.observe().legal_actions,'source discard not legal')
                    env.step(a)
                    losses[who][card]-=1
                check(not any(any(v) for v in losses.values()),'discard transfer incomplete')
            elif k in (9.1,9.2,9.3,9.4):
                if k==9.1:
                    a=Action('PLAY_KNIGHT_CARD')
                elif k==9.4:
                    a=Action('PLAY_ROAD_BUILDING')
                elif k==9.3:
                    cards=[r for r,n in zip(RESOURCES,delta(actor)) for _ in range(n)]
                    check(1<=len(cards)<=2,'year-of-plenty picks ambiguous')
                    choices=[a for a in v.legal_actions if a.kind=='PLAY_YEAR_OF_PLENTY' and
                             Counter(x for x in (a.resource,a.second_resource) if x)==Counter(cards)]
                    check(len(choices)==1,'year-of-plenty menu ambiguity')
                    a=choices[0]
                else:
                    cards=[r for r,n in zip(RESOURCES,delta(actor)) if n>0]
                    declaration=(declared_monopolies or {}).get(idx)
                    declared=declaration[0] if declaration is not None else None
                    if declaration is not None:
                        check(declaration[1]==sum(max(0,n) for n in delta(actor)),
                              'wire/SQL Monopoly payout mismatch')
                    if not cards and declared is not None:
                        check(declared in RESOURCES and not any(any(delta(i)) for i in range(4)),
                              'unexpected transfer on a zero-card Monopoly')
                        cards=[declared]
                        normalized['wire_confirmed_zero_card_monopoly']+=1
                    check(len(cards)==1 and (declared is None or cards[0]==declared),
                          'monopoly without identifiable transfer')
                    a=Action('PLAY_MONOPOLY',resource=cards[0])
                t.score(idx,a,'normal' if v.context.has_rolled else 'before_roll','public_card_play')
                env.step(a)
            else:
                raise PrefixEnd(f'unsupported SQL action {k}')
            # The rolled actor in the SQL discard prompt is the roller even
            # though the native cursor has already shifted to a discarding seat.
            compare_state(after,actor=False)
            last_validated_id=int(after[0])
            if env.winner is not None:
                break
        reason='terminal' if env.winner is not None else 'end of verified records'
    except PrefixEnd as exc:
        reason=str(exc)
    return t.results(stop_index=idx,reason=reason,source_action_count=len(actions),strict_public_stop=strict_end,
                     setup_pieces=z,source_starting_seat=start,normalized=normalized,
                     last_validated_sql_state=last_validated_id)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--development',action='store_true')
    p.add_argument('--roots',type=Path)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--captures',type=Path)
    args=p.parse_args()
    data=load_games([DEV] if args.development else LEAGUE)
    result=[]
    for gid,record in sorted(data.items()):
        if args.captures:
            args.captures.mkdir(parents=True,exist_ok=True)
            with gzip.open(args.captures/(gid+'.jsonl.gz'),'wt',compresslevel=6) as captures:
                row=evaluate(gid,record,args.roots,captures)
        else:
            row=evaluate(gid,record,args.roots)
        result.append(row)
        print(gid, row['reason'],row['stop_index'],len(row['actions']),len(row['trades']),row['roots'],flush=True)
    args.out.parent.mkdir(exist_ok=True,parents=True)
    args.out.write_bytes(gzip.compress(('\n'.join(json.dumps(r,separators=(',',':')) for r in result)+'\n').encode(),mtime=0))


if __name__=='__main__' and '--inspect-dev' not in sys.argv:
    main()
