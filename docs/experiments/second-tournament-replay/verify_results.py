"""Cross-check published decision labels against the stateful actor and optional repeated game results."""
import argparse
import gzip
import json
from pathlib import Path

from stac_native import HERE, LEAGUE, evaluate, load_games
from trade_eval import _offer_record


def pairs(rows):
    result={}
    for row in rows:
        data=row['pair'].copy()
        data.pop('decision_ms')
        key=tuple(data[k] for k in ('game_id','family','domain'))
        assert key not in result
        result[key]=data
    return result


def verify(repeat):
    from continuations import identity
    identity()
    with gzip.open(HERE/'stac-planner-actions.jsonl.gz','rt') as f:
        original={r['id']:r for r in map(json.loads,f)}
    checked={}
    for game,record in load_games(LEAGUE).items():
        expected={r['event_index']:r for r in original[game]['trades']}
        seen=set()
        def visit(gid, i, before, env, start, policies):
            if i not in expected:
                return
            v=env.observe()
            guess=_offer_record(policies[v.player_id].propose(v))
            assert guess==expected[i]['primary_proposal'] and i not in seen, (gid,i)
            seen.add(i)
        result=evaluate(game,record,None,visit=visit)
        assert seen==set(expected)
        without_latency=lambda rows:[{k:v for k,v in r.items() if k!='latency_ms'} for r in rows]
        assert json.loads(json.dumps(without_latency(result['actions'])))==without_latency(original[game]['actions'])
        checked[game]=len(seen)
    report={'warmed_proposal_matches_per_game':checked,'reproduced_proposals':sum(checked.values()),
            'compared_ordinary_action_records':sum(len(r['actions']) for r in original.values())}
    if repeat:
        with gzip.open(HERE/'stac-continuations/paired-games.jsonl.gz','rt') as f:
            historical=pairs(map(json.loads,f))
        repeated=pairs(json.loads(p.read_bytes()) for p in (repeat/'cases').glob('*.json'))
        assert len(historical)==120 and repeated==historical
        report['independent_full_game_repeat_pairs_identical_excluding_latency']=len(repeated)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--repeat',type=Path)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    args.out.write_text(json.dumps(verify(args.repeat),indent=2)+'\n')
