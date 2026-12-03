"""Force the first choice on the reconstructed Brazil 2024 final; one map only."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from multiprocessing import get_context
from pathlib import Path

from catanatron.models.map import CatanMap, PORT_DIRECTION_TO_NODEREFS
from catanatron.models.tiles import LandTile, Port, Water
from colonist_rl.catanatron_topology import CorrectedBoard
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.multi_plan_policy import MultiPlanPolicy, recipe_placement
from colonist_rl.planner.opening_position_value import setup_stage
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import DRAFT_LINEUPS, finish_game, new_match, play_setup
from tools.joint_strategy_study import validate_pair

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from audit_brazil_final import board_and_sites
from study import ObservedTape
P=json.loads((HERE/'protocol.json').read_text())
AUDIT=json.loads((HERE.parent/'brazil-2024-final-audit.json').read_text())
FOCAL=1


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


class CaioPrefix:
    def __init__(self,delegate,site,road):
        self.delegate=delegate
        self.site=site
        self.road=road
        self.count=0

    def act(self,view):
        if self.count<2:
            kind,target=(("BUILD_SETTLEMENT",self.site),("BUILD_ROAD",self.road))[self.count]
            self.count+=1
            return next(a for a in view.legal_actions if a.kind==kind and a.target==target)
        return self.delegate.act(view)


def game(job, arm):
    prefix,rotation,domain=job
    public,sites=board_and_sites()
    seed=198772000+rotation
    match=new_match(seed,FOCAL,'hybrid')
    implant(match.env,public)
    caio_site,caio_road=sites[0][prefix]
    match.policies[0]=CaioPrefix(match.policies[0],caio_site,caio_road)
    published=sites[1][0][0]
    fact=next(r for r in AUDIT["conditional_roots"]
              if r["caio_first_vertex"]==caio_site and r["felipe_settlement_number"]==1)
    root={}
    def pick(v,raw):
        default=recipe_placement(v,raw)
        if setup_stage(v)!=1:
            return default
        assert len(v.buildings)==1 and v.buildings[0].vertex==caio_site
        assert len(v.roads)==1 and v.roads[0].edge==caio_road
        assert sorted(a.target for a in v.legal_actions)==fact["legal_settlement_vertices"]
        assert default.target in fact["recipe_full_legal_menu"]["recipe_top_vertices"]
        chosen=next(a for a in v.legal_actions if a.target==published) if arm=='published' else default
        root.update(chosen=chosen.target,recipe=default.target,published=published)
        return chosen
    _,setup=play_setup(match,pick)
    assert root and match.policies[0].count==2 and len(setup)==16
    # Same exogenous tape across both possible Caio prefixes, conditional on rotation/domain.
    tape_seed=_key(seed,domain,FOCAL)
    tape=ObservedTape(tape_seed,match)
    outcome=finish_game(match,MultiPlanPolicy(),tape)
    assert outcome['won']==(outcome['winner']==FOCAL)
    trace=[(s['actor'],s['prompt'],s['action']['target']) for s in setup]
    return {**outcome,"first":tape.first,"setup":trace,"root":root,"tape_seed":tape_seed}


def assignment(job):
    prefix,rotation,domain=job
    a,b=game(job,'recipe'),game(job,'published')
    validate_pair(a,b)
    assert a['setup'][:2]==b['setup'][:2]
    return {"prefix":prefix,"rotation":rotation,"domain":domain,"recipe":a,"published":b}


def run(role):
    folder=HERE/role
    folder.mkdir(exist_ok=False)
    (folder/'cases').mkdir()
    domains=[P['smoke_domain']] if role=='smoke' else P['evaluation_domains']
    rotations=[0] if role=='smoke' else range(3)
    jobs=[(p,r,d) for p in (0,1) for r in rotations for d in domains]
    files=[Path(__file__),HERE/'protocol.json',HERE.parent/'brazil-2024-final.json',HERE.parent/'audit_brazil_final.py']
    manifest={"engine":verify_engine_installation(),"jobs":jobs,
              "sha256":{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in files}}
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    rows=[]
    with _single_thread_environment(), ProcessPoolExecutor(max_workers=2 if role=='smoke' else 6,
                 initializer=_configure_worker,mp_context=get_context('spawn')) as pool:
        for row in pool.map(assignment,jobs):
            p,r,d=row['prefix'],row['rotation'],row['domain']
            (folder/'cases'/f'{p}-{r}-{d}.json').write_text(json.dumps(row,separators=(',',':'))+'\n')
            rows.append(row)
    result=[]
    for p in (0,1):
        sub=[c for c in rows if c['prefix']==p]
        summary={'prefix_index':p,'caio_site_and_road':board_and_sites()[1][0][p],'pairs':len(sub)}
        for arm in ('recipe','published'):
            games=[c[arm] for c in sub]
            summary[arm]={'first_site':sorted({g['root']['chosen'] for g in games}),
                'wins':sum(g['won'] for g in games),
                'point_by_32':sum(any(g['first'].get(f'1:{k}',999)<=32
                                      for k in ('BUILD_SETTLEMENT','BUILD_CITY')) for g in games)}
        deltas=[int(c['published']['won'])-int(c['recipe']['won']) for c in sub]
        summary.update(gained=deltas.count(1),lost=deltas.count(-1))
        result.append(summary)
    (folder/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    print(role, result,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('role',choices=('smoke','evaluation'))
    run(parser.parse_args().role)
