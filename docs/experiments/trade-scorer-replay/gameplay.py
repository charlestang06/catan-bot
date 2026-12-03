"""Fresh guarded proposer trials. All arms share the same ordinary planner and chance schedule."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from time import perf_counter_ns

import numpy as np
from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.goal_trade import propose_goal_trade
from colonist_rl.simulator import corrected_game
from freeze_boards import HERE
from continuations import (Chance, canonical_offer, check_choice, encode, identity,
                           layout_hash, offer_window, opponent_class, seed)
from learned_trade import make_policy
from road_trade import RoadTradePolicy

ARMS={'baseline':PlannerPolicy,'road':RoadTradePolicy,'learned':make_policy}
PAID={'BUILD_CITY','BUILD_ROAD','BUY_DEVELOPMENT_CARD','BUILD_SETTLEMENT'}
BOARDS=json.loads((HERE/'boards.json').read_bytes())
PROTOCOL=json.loads((HERE/'protocol.json').read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@lru_cache(maxsize=1)
def receipt():
    lock=json.loads((HERE/'model-lock.json').read_bytes())
    for file,expected in lock['inference_files'].items():
        if sha(HERE/file)!=expected:
            raise ValueError(f'frozen model changed: {file}')
    assert BOARDS['baseline']==identity() and BOARDS['protocol_sha256']==sha(HERE/'protocol.json')
    return {**lock['inference_files'],'runner':sha(Path(__file__)), 'boards':sha(HERE/'boards.json')}


def after_aid(item):
    return {k:v for k,v in item.items() if k!='observation'}


def game(board,assignment,arm):
    env=corrected_game(cache_observations=True)
    view=env.reset(board)
    assert layout_hash(view.board)==BOARDS['boards'][str(board)]['layout']
    chance=Chance(env,assignment['chance'])
    seat=assignment['seat']
    focal=ARMS[arm]()
    assert type(focal).act is PlannerPolicy.act
    policies={seat:focal}
    replies={}
    proposer={seat:focal.propose}
    for offset,role in enumerate(assignment['clockwise'],1):
        other=(seat+offset)%4
        heuristic=HeuristicPolicy()
        if role=='planner':
            policy=PlannerPolicy()
            proposer[other]=policy.propose
            replies[other]=policy
        else:
            policy=heuristic if role=='heuristic' else opponent_class()(role)
            replies[other]=heuristic
            proposer[other]=propose_goal_trade
        policies[other]=policy
    journal=hashlib.sha256()
    setup=[]; latencies=[]; offers=[]; window_trace={}
    windows=set(); choices=Counter()
    pending=None; waiting_spend=None
    while True:
        view=env.observe()
        actor=view.player_id; turn=view.context.turn_number
        token=(turn,actor)
        if offer_window(view) and token not in windows:
            windows.add(token)
            start=perf_counter_ns()
            offer=proposer[actor](view)
            elapsed=(perf_counter_ns()-start)/1e6
            if actor==seat:
                latencies.append(elapsed)
                window_trace[turn]=journal.hexdigest()
            if offer is not None:
                check_choice(view,offer)
                if actor==seat:
                    incumbent=offer if arm=='baseline' else PlannerPolicy.propose(focal,view)
                    if incumbent:
                        assert (incumbent.recipient,incumbent.give,incumbent.receive)==(offer.recipient,offer.give,offer.receive)
                    paid_before={a.kind for a in view.legal_actions}&PAID
                    pending=dict(turn=turn,recipient=offer.recipient,give=offer.give,receive=offer.receive,
                                 extra=incumbent is None,paid_before=sorted(paid_before),first_spend=None,
                                 accepted=False, newly_legal=[],trace_before=journal.hexdigest())
                    if pending['extra'] and not any(x['extra'] for x in offers):
                        pending['observation']=observation_to_dict(view)
                    offers.append(pending)
                journal.update(encode([turn,actor,'offer',offer.recipient,offer.give,offer.receive]))
                env.offer_trade(canonical_offer(env,offer))
                continue
        who=policies[actor] if actor==seat or view.context.offer is None else replies[actor]
        if isinstance(who,HeuristicPolicy):
            slot=(turn,actor,view.context.kind)
            who.rng.seed(seed(assignment['chance'],'policy',*slot,choices[slot]))
            choices[slot]+=1
        action=check_choice(view,who.act(view))
        if view.context.kind in ('BUILD_INITIAL_ROAD','BUILD_INITIAL_SETTLEMENT'):
            setup.append([actor,action.kind,action.target])
        if waiting_spend is not None:
            if waiting_spend['turn']!=turn:
                waiting_spend=None
            elif actor==seat and action.kind in PAID:
                waiting_spend['first_spend']=action.kind
                waiting_spend=None
        journal.update(encode([turn,actor,'act',asdict(action)]))
        result=chance.step(env,view,action)
        if pending is not None:
            assert view.context.offer is not None and actor==pending['recipient']
            assert action.kind in ('ACCEPT_TRADE','REJECT_TRADE')
            pending['accepted']=action.kind=='ACCEPT_TRADE'
            if pending['accepted']:
                after=result.observation
                assert after.player_id==seat and after.context.turn_number==turn
                pending['newly_legal']=sorted(({a.kind for a in after.legal_actions}&PAID)-set(pending['paid_before']))
                waiting_spend=pending
            pending=None
        if result.terminated or result.truncated:
            if result.truncated or result.winner is None:
                raise RuntimeError(f'unresolved {board=} {seat=} {arm=}')
            break
    assert len(setup)==16
    return dict(won=result.winner==seat,winner=result.winner,turns=turn,offers=offers,setup=setup,
                trace=journal.hexdigest(),windows=window_trace,latencies=latencies,rolls=chance.rolls)


def run_case(job):
    board,assignment=job
    sources=receipt()
    # Rotate timing order independently of scorer quality.
    shift=(board+assignment['seat'])%3
    names=list(ARMS)
    runs={arm:game(board,assignment,arm) for arm in names[shift:]+names[:shift]}
    baseline=runs['baseline']
    for arm,r in runs.items():
        assert r['setup']==baseline['setup']
        n=min(len(r['rolls']),len(baseline['rolls']))
        assert r['rolls'][:n]==baseline['rolls'][:n] and n>0
        first=next((x for x in r['offers'] if x['extra']),None)
        if first:
            assert baseline['windows'][first['turn']]==first['trace_before']
        else:
            assert r['trace']==baseline['trace'] and r['winner']==baseline['winner']
    examples={}
    metrics={}
    for arm,r in runs.items():
        for o in r['offers']:
            if 'observation' in o:
                examples[arm]={'decision':o.pop('observation'), 'offer':after_aid(o)}
                break
        metrics[arm]={k:r[k] for k in ('won','winner','turns','trace','latencies','offers')}
    return dict(board=board,seat=assignment['seat'],layout=BOARDS['boards'][str(board)]['layout'],
                lineup=assignment['clockwise'],chance=assignment['chance'],source=sources,
                arms=metrics,first_changes=examples,setup=baseline['setup'])


def case_id(r):
    return (r['board'],r['seat'])


def summarize(rows):
    boards=sorted({r['board'] for r in rows})
    assert rows and all({r['seat'] for r in rows if r['board']==b}=={0,1,2,3} for b in boards)
    summary={}
    for name in ARMS:
        net=[]; discord=Counter(); offers=[]; costs=[]; changed=0
        for board in boards:
            change=0
            for row in rows:
                if row['board']!=board:
                    continue
                curr=row['arms'][name]; ref=row['arms']['baseline']
                change+=int(curr['won'])-int(ref['won'])
                discord['both' if curr['won'] and ref['won'] else 'candidate_only' if curr['won'] else 'baseline_only' if ref['won'] else 'neither']+=1
                offers.extend(curr['offers']);costs.extend(curr['latencies'])
                changed+=name in row['first_changes']
            net.append(change/4)
        rng=np.random.default_rng(198955099)
        bootstrap=np.asarray(net)[rng.integers(len(net),size=(20000,len(net)))].mean(axis=1)
        extra=[o for o in offers if o['extra']]
        accepted=[o for o in extra if o['accepted']]
        summary[name]=dict(games=len(rows),boards=len(boards),wins=discord['both']+discord['candidate_only'],
                           discordance=dict(discord),delta=float(np.mean(net)),whole_board_ci95=np.quantile(bootstrap,[.025,.975]).tolist(),
                           changed_games=changed,offer_windows=len(costs),offers=len(offers),accepted=sum(x['accepted'] for x in offers),
                           extra=len(extra),extra_accepted=len(accepted),next_spend_after_accepted_extra=dict(Counter(o['first_spend'] or 'none' for o in accepted)),
                           spent_on_newly_funded_kind=sum(o['first_spend'] in o['newly_legal'] for o in accepted),
                           proposal_ms_median_p95=np.quantile(costs,[.5,.95]).tolist(),
                           by_pool={pool:dict(games=len(rs),wins=sum(r['arms'][name]['won'] for r in rs),
                                             baseline_wins=sum(r['arms']['baseline']['won'] for r in rs))
                                    for pool in ('planner','heuristic') if (rs:=[r for r in rows if pool in r['lineup']])})
    return summary


def write_gz(path, rows):
    raw=b''.join(encode(row)+b'\n' for row in rows)
    tmp=path.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(raw,compresslevel=7,mtime=0))
    tmp.replace(path)


def run(panel,workers):
    source=receipt()
    jobs=[(int(b),slot) for b,spec in BOARDS['boards'].items() if spec['panel']==panel for slot in spec['slots']]
    out=HERE.parents[2]/'runs/trade-scorer-replay'/panel
    out.mkdir(parents=True,exist_ok=True)
    paths={(board,slot['seat']):out/f"{board}-{slot['seat']}.jsonl.gz" for board,slot in jobs}
    missing=[]
    rows=[]
    for job in jobs:
        path=paths[job[0],job[1]['seat']]
        if not path.exists():missing.append(job);continue
        with gzip.open(path,'rt') as f:r=json.load(f)
        assert r['source']==source and case_id(r)==(job[0],job[1]['seat'])
        rows.append(r)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        from concurrent.futures import as_completed
        for future in as_completed([pool.submit(run_case,job) for job in missing]):
            r=future.result()
            write_gz(paths[case_id(r)],[r]);rows.append(r)
    rows.sort(key=case_id)
    dest=HERE/'gameplay'/panel
    dest.mkdir(parents=True,exist_ok=True)
    (dest/'summary.json').write_text(json.dumps(summarize(rows),indent=2)+'\n')
    # One actor-visible changed decision per candidate and board-seat, with subsequent outcome.
    write_gz(dest/'cases.jsonl.gz',rows)
    print(panel,len(rows), 'paired assignments verified',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('panel',choices=('smoke','screen','confirmation'))
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    run(args.panel,args.workers)
