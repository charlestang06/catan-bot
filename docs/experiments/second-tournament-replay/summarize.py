"""Summarize matched human decision labels; keep chance, forced and trade prompts separate."""
import gzip
import json
from collections import Counter, defaultdict
from statistics import median

import numpy as np
from colonist_rl.adapters.observation_io import view_from_dict
from native_replay import HERE
from stac_native import LEAGUE, load_games, decode_players, hand
from trade_eval import summarize_trades, summarize_responses


def read_rows(path):
    with gzip.open(path,'rt') as f:
        return list(map(json.loads,f))


def rates(rows):
    timings=[r['latency_ms'] for r in rows]
    return dict(n=len(rows), games=len({r['game_id'] for r in rows}),
                exact=sum(r['exact'] for r in rows), kind_only_or_exact=sum(r['kind_match'] for r in rows),
                uniform_expected_exact=sum(1/r['legal'] for r in rows),
                latency_median_ms=median(timings) if rows else None,
                latency_p95_ms=float(np.quantile(timings,0.95)) if rows else None)


def summarize():
    results=read_rows(HERE/'stac-planner-actions.jsonl.gz')
    records=load_games(LEAGUE)
    phases=defaultdict(list)
    per_game=[]
    trades=[]
    responses=[]
    confirmations=0
    for trial in results:
        game=trial['id']
        key,states,actions,draft,rolls=records[game]
        snapshots=read_rows(HERE/'player-views'/(game+'.jsonl.gz'))
        for line in snapshots:
            v=view_from_dict(line['observation'])
            assert v.player_id==v.context.actor and v.legal_actions
            assert v.hand==hand(decode_players(states[line['before_state']][13])[line['source_seat']])
            confirmations+=1
        source_deals=0
        for i,k,b,a in actions:
            if k!=1 or b not in states or a not in states: continue
            changed=[i for i,(p,q) in enumerate(zip(decode_players(states[b][13]),decode_players(states[a][13])))
                     if p[18:24]!=q[18:24]]
            if len(changed)==2:
                source_deals+=1
        strict=trial['strict_public_stop']
        for r in trial['actions']:
            human=r['human']['kind']
            discretionary='choice' if r['legal']>1 else 'forced'
            phases['all_'+discretionary].append(r)
            if r['phase']!='chance' and r['legal']>1:
                phases['strategic_choice'].append(r)
            if strict and r['event_index']<=strict[0]:
                phases['strict_public_'+discretionary].append(r)
            family=r['phase']+'_'+human
            phases[family+'_'+discretionary].append(r)
            if r['phase']=='normal' and human in ('BUILD_CITY','BUILD_SETTLEMENT','BUILD_ROAD','BUY_DEVELOPMENT_CARD'):
                phases['normal_paid_build_'+discretionary].append(r)
        trades.extend(trial['trades'])
        responses.extend(trial['responses'])
        per_game.append(dict(id=game,total_source_actions=len(actions),source_rolls=len(rolls),
                             source_completed_two_party_transfers=source_deals, native_planner_scored=len(trial['actions']),
                             captures=len(snapshots), trade_rows=len(trial['trades']),
                             matches_human_completed_domestic=sum(r['next_completed_domestic'] for r in trial['trades']),
                             cutoff=trial['stop_index'], reason=trial['reason'], strict_public_stop=strict,
                             validated_sql_state=trial['last_validated_sql_state'], normalized=trial['normalized']))
    windows=[r for r in trades if r['deployment_window']]
    return dict(games=per_game,validated_pre_action_captures=confirmations,
                planner={k:rates(v) for k,v in sorted(phases.items())},
                proposal_all_eligible_states=summarize_trades(trades),
                proposal_first_window=summarize_trades(windows),
                hypothetical_recipients_of_completed_deals=summarize_responses(responses))


if __name__=='__main__':
    (HERE/'stac-planner-summary.json').write_text(json.dumps(summarize(),indent=2)+'\n')
