"""Evaluate real actions on the corrected simulator's pre-action player view."""
from __future__ import annotations
from dataclasses import asdict, replace
from pathlib import Path
import sys
import time
from unittest.mock import patch

from catanatron.models.map import CatanMap, PORT_DIRECTION_TO_NODEREFS
from catanatron.models.tiles import LandTile, Port, Water
from colonist_rl.board import BoardSpec, Port as PublicPort
from colonist_rl.catanatron_topology import CorrectedBoard
from colonist_rl.contracts import Action, RESOURCES, TradeOffer
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.simulator import FourPlayerGame
from trade_eval import score_trades, score_response

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'tournament-replays-2026-12-02/report/elite-analysis'))
from openings import geometry, validate_draft, log_grants, setup_log, board_fingerprints

# Board implantation from the previously checked Brazil replay-fork/replay.py.
def implant(env, public):
    """Construct new backend land and water tiles, keeping the pinned graph's node IDs."""
    old_map = env.game.state.board.map
    original_vertex_xy = {n:env.board.vertices[v] for n,v in env._node_to_vertex.items()}
    terrains = {}
    for face in public.tiles:
        coord=(face.q,-face.q-face.r,face.r)
        old=old_map.land_tiles[coord]
        terrains[coord]=LandTile(old.id, face.resource if face.number else None,
                                face.number or None, old.nodes,old.edges)
    shore = {frozenset(public.vertices[v] for v in port.vertices):(i,port)
             for i,port in enumerate(public.ports)}
    matched = set()
    for coord,tile in old_map.tiles.items():
        if isinstance(tile, LandTile):
            continue
        terrains[coord] = Water(tile.nodes,tile.edges)
        for direction, refs in PORT_DIRECTION_TO_NODEREFS.items():
            xy = frozenset(original_vertex_xy.get(tile.nodes[n]) for n in refs)
            if xy in shore:
                i,port=shore[xy]
                assert xy not in matched and isinstance(terrains[coord],Water)
                terrains[coord]=Port(i,port.resource,direction,tile.nodes,tile.edges)
                matched.add(xy)
    assert matched==set(shore) and len(matched)==9
    catan_map=CatanMap.from_tiles(terrains)
    env.game.state.board=CorrectedBoard(catan_map)
    env._make_board()
    env._observations.clear()
    env._refresh_actions()
    view=env.observe()
    # Re-conversion checks exact IDs as well as incidence and face assignments.
    assert replace(view.board,ports=public.ports)==public
    port_keys=lambda b:{(frozenset(p.vertices),p.resource,p.ratio) for p in b.ports}
    assert port_keys(view.board)==port_keys(public)
    assert view.robber_tile==next(t.id for t in public.tiles if t.number==0)
    for port in public.ports:
        assert set(env._vertex_to_node[v] for v in port.vertices)<=catan_map.port_nodes[port.resource]
    assert len(catan_map.land_nodes)==54



def from_layout(tiles, ports):
    coordinates = [((x - y//3)//2, y//3) for x,y,_,_ in tiles]
    spec = BoardSpec.from_hexes(coordinates, [t[2].upper() for t in tiles], [t[3] for t in tiles])
    return replace(spec, ports=tuple(
        PublicPort(tuple(sorted(spec.vertices.index(tuple(v)) for v in ends)),
                   None if r=='generic' else r.upper(), 3 if r=='generic' else 2) for r,ends in ports))


def vector(cards):
    if set(cards) - {r.lower() for r in RESOURCES}:
        raise ValueError('unresolved resource')
    return tuple(cards.count(r.lower()) for r in RESOURCES)


def action_dict(action):
    return {k:v for k,v in asdict(action).items() if v is not None and v != (0,)*5}


class PrefixEnd(Exception):
    """The source no longer determines the exact next action or state."""


class Trial:
    def __init__(self, game_id, public, layout_id, root_dir, seed=198823000):
        self.id = game_id
        self.layout_id = layout_id
        self.env = FourPlayerGame(corrected_topology=True, cache_observations=True)
        self.env.reset(seed)
        implant(self.env, public)
        self.policies = [PlannerPolicy() for _ in range(4)]
        self.root_dir = root_dir
        self.root_families = set()
        self.windows = set()
        self.actions, self.trades, self.responses = [],[],[]

    def root(self, family, human):
        if self.root_dir is None or family in self.root_families:
            return
        from continuations import save_root
        save_root(self.root_dir, game_id=self.id, family=family, env=self.env,
                  human=human, policies=self.policies, layout_id=self.layout_id,
                  proposal_available=(self.env.observe().context.turn_number,self.env.current_player) not in self.windows)
        self.root_families.add(family)

    def score(self, index, human, phase, evidence, family=None):
        view = self.env.observe()
        human_trade = isinstance(human, TradeOffer)
        if not human_trade and human not in view.legal_actions:
            raise PrefixEnd('recorded action outside native legal menu')
        if human_trade and (view.player_id!=human.proposer or
                any(n>h for n,h in zip(human.give,view.hand)) or
                any(n>h for n,h in zip(human.receive,self.env._hand(human.recipient)))):
            raise PrefixEnd('recorded trade cannot be executed')
        if family:
            self.root(family,human)
        if phase=='normal':
            tr = score_trades(view,game_id=self.id,event_index=index,observed_next_offer=human if human_trade else None,
                              human_action_kind='DOMESTIC_TRADE' if human_trade else human.kind)
            if tr['eligible']:
                turn_key = (view.context.turn_number,view.player_id)
                tr['deployment_window'] = turn_key not in self.windows
                self.windows.add(turn_key)
                self.trades.append(tr)
        if human_trade:
            recipient = self.env.offer_trade(human)
            accept = next((a for a in recipient.legal_actions if a.kind=='ACCEPT_TRADE'),None)
            if accept is None:
                raise PrefixEnd('recorded recipient cannot fund accepted offer')
            self.responses.append(score_response(recipient,game_id=self.id,event_index=index,
                                                 observed_accept=True,explicit_response=False))
            self.env.step(accept)
            return
        started = time.perf_counter_ns()
        predicted = self.policies[view.player_id].act(view)
        ms = (time.perf_counter_ns()-started)/1e6
        if predicted not in view.legal_actions:
            raise AssertionError('planner produced illegal action')
        self.actions.append(dict(game_id=self.id,event_index=index,seat=view.player_id+1,phase=phase,
            turn=view.context.turn_number,legal=len(view.legal_actions),hand=view.hand,
            human=action_dict(human),planner=action_dict(predicted),exact=(human==predicted),
            kind_match=(human.kind==predicted.kind),target_evidence=evidence,latency_ms=ms))

    def results(self, **facts):
        return dict(id=self.id, layout_id=self.layout_id, actions=self.actions,trades=self.trades,
                    responses=self.responses,roots=sorted(self.root_families),**facts)


def event_frames(row):
    events, offset, previous, result = row['events'], 0, None, {}
    for frame in row.get('frames',[]):
        added = frame['addedEvents']
        if events[offset:offset+len(added)]!=added:
            raise PrefixEnd('frame log is not prefix-aligned')
        for idx in range(offset, offset+len(added)):
            result[idx]=(previous,frame)
        previous=frame
        offset+=len(added)
    return result


def normal_build(view, piece, frame_pair, color):
    kind='BUILD_'+piece.upper()
    options=[a for a in view.legal_actions if a.kind==kind]
    if frame_pair and frame_pair[0] is not None:
        before,after=frame_pair
        key='roads' if piece=='road' else 'buildings'
        diff=set(map(tuple,after[key])) - set(map(tuple,before[key]))
        xy=[(x,y) for sprite,x,y in diff if sprite==f'{piece}-def-{color}']
        if len(xy)==1:
            if piece=='road':
                points=[(view.board.vertices[a][0]+view.board.vertices[b][0],
                         view.board.vertices[a][1]+view.board.vertices[b][1]) for a,b in view.board.edges]
            else:
                points=list(view.board.vertices)
            return Action(kind,target=points.index(xy[0])),'board_difference'
    if len(options)==1:
        return options[0],'unique_legal_target'
    raise PrefixEnd('ambiguous '+piece+' target')


def replay(row, root_dir=None):
    events, game_id=row['events'],row['id']
    board=geometry(row['board'])
    split=setup_log(events)
    draft,_=validate_draft(row,board)
    public=from_layout(board[0],board[4])
    layout_id=board_fingerprints(board)['terrain_numbers_ports']
    t=Trial(game_id,public,layout_id,root_dir)
    setup_indices=[i for i,e in enumerate(events[:split]) if e[0]=='build']
    grants=log_grants(events[:split])
    frames=event_frames(row)
    edge_lookup={tuple(sum(uv) for uv in zip(public.vertices[a],public.vertices[b])):i for i,(a,b) in enumerate(public.edges)}
    for j,pick in enumerate(draft):
        site=public.vertices.index(tuple(pick['vertex']))
        for offset,action in enumerate([Action('BUILD_SETTLEMENT',target=site),Action('BUILD_ROAD',target=edge_lookup[pick['road']])]):
            if t.env.current_player!=pick['seat']-1:
                raise ValueError('setup actor mismatch')
            t.score(setup_indices[2*j+offset], action,'setup','two_verified_draft_snapshots',
                    'first_settlement' if j==0 and offset==0 else None)
            t.env.step(action)
    for p in range(4):
        cards=tuple(grants[p+1].get(r.lower(),0) for r in RESOURCES)
        if cards!=t.env._hand(p):
            raise ValueError('setup grant mismatch')
    idx=split
    try:
        while idx<len(events):
            e=events[idx]
            kind=e[0]
            v=t.env.observe()
            if kind=='trade' and e[2]!='bank':
                a,b=e[1]-1,e[2]-1
                give,receive=vector(e[3]),vector(e[4])
                if b==v.player_id:
                    a,b,give,receive=b,a,receive,give
                if a!=v.player_id:
                    raise PrefixEnd('turn owner absent from exchange')
                t.score(idx,TradeOffer('public-'+str(idx),a,b,give,receive),'normal','completed_public_exchange','first_domestic_trade')
                idx+=1
                continue
            if len(e)<2 or type(e[1])!=int or e[1]-1!=v.player_id:
                raise PrefixEnd('missing or different acting seat for '+kind)
            if kind=='roll':
                a=Action('ROLL')
                t.score(idx,a,'chance','public_dice')
                before=[t.env._hand(p) for p in range(4)]
                with patch('catanatron.apply_action.roll_dice',return_value=tuple(e[2:])):
                    t.env.step(a)
                idx+=1
                start=idx
                while idx<len(events) and events[idx][0]=='production_or_grant':
                    idx+=1
                gains=log_grants(events[start:idx])
                for p in range(4):
                    expected=tuple(new-old for old,new in zip(before[p],t.env._hand(p)))
                    if expected!=tuple(gains[p+1].get(r.lower(),0) for r in RESOURCES):
                        raise PrefixEnd('public/native production mismatch')
                continue
            if kind=='end':
                a,evidence=Action('END_TURN'),'turn_end'
            elif kind=='trade':
                a,evidence=Action('MARITIME_TRADE',give=vector(e[3]),receive=vector(e[4])),'public_bank_terms'
            elif kind=='build':
                a,evidence=normal_build(v,e[2],frames.get(idx),row['pieceColors'][v.player_id])
            elif kind=='buy_dev':
                a,evidence=Action('BUY_DEVELOPMENT_CARD'),'public_purchase'
            elif kind=='move_robber':
                frame=frames.get(idx)
                if not frame or frame[1].get('robber') is None:
                    raise PrefixEnd('robber destination unavailable')
                point=tuple(frame[1]['robber'])
                target=next((tile.id for tile in v.board.tiles if (2*tile.q+tile.r,3*tile.r)==point),None)
                if target is None:
                    raise PrefixEnd('robber destination unresolved')
                victim=None
                if idx+1<len(events) and events[idx+1][0]=='rob':
                    robbery=events[idx+1]
                    if len(robbery)!=3 or robbery[1]!=e[1] or type(robbery[2])!=int:
                        raise PrefixEnd('robber victim unresolved')
                    victim=robbery[2]-1
                a,evidence=Action('MOVE_ROBBER',target=target,partner=victim),'robber_frame_and_public_victim'
            else:
                raise PrefixEnd('unsupported or concealed '+kind)
            t.score(idx,a,'normal',evidence,'first_paid_build' if kind in ('build','buy_dev') else None)
            if kind=='buy_dev':
                raise PrefixEnd('private development draw following scored purchase')
            if kind=='move_robber' and victim is not None:
                if sum(bool(n) for n in t.env._hand(victim))!=1:
                    raise PrefixEnd('private stolen card following scored robber move')
                idx+=1
            t.env.step(a)
            idx+=1
    except PrefixEnd as exc:
        return t.results(stop_index=idx,reason=str(exc),source_event_count=len(events))
    return t.results(stop_index=idx,reason='end of log',source_event_count=len(events))
