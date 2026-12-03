"""Paired standings using the repository's tournament scoring and board bootstrap."""
from pathlib import Path
from collections import Counter
import json
import numpy as np
from colonist_rl.standings import score_table

root=Path(__file__).parent
arms=('ordinary','deny','balanced')
metrics=('win','vp','place','share','second','third','fourth')
rows=[json.loads(s) for s in (root/'scores.jsonl').read_text().splitlines()]
lookup={(r['seed'],r['arm']):r for r in rows}
assert len(lookup)==len(rows)==192
seeds=range(8401200,8401264)
values=[]
for seed in seeds:
    board=[]
    for arm in arms:
        r=lookup[seed,arm]
        assert r['focal_index']==seed%4
        won=r['winner_index']==r['focal_index']
        assert won==(r['winner']=='bot:colonist')
        assert r['plan']==lookup[seed,'ordinary']['plan']
        f=score_table(r['scores'],r['winner_index'])[r['focal_index']]
        board.append([int(won),f.tournament_vp,f.rank,f.vp_share,*f.place_credits[1:]])
    values.append(board)
v=np.array(values)
draws=np.random.default_rng(8401200).multinomial(64,[1/64]*64,20000)
out={'games_per_arm':64,'arms':{},'comparisons':{}}
for i,arm in enumerate(arms):
    out['arms'][arm]=dict(zip(metrics,v[:,i].mean(axis=0)))
    out['arms'][arm]['wins']=int(v[:,i,0].sum())
for ref,i in ((0,1),(0,2),(1,2)):
    def compare(mask):
        a=v[mask,ref];b=v[mask,i];delta=b-a
        w=draws[:,mask]
        w=w[w.sum(axis=1)>0]
        ci=np.quantile((w@delta)/w.sum(axis=1)[:,None],[.025,.975],axis=0)
        return dict(n=len(a),gained=int(sum(b[:,0]>a[:,0])),lost=int(sum(a[:,0]>b[:,0])),
                    rank_better=int(sum(b[:,2]<a[:,2])),rank_worse=int(sum(b[:,2]>a[:,2])),
                    deltas={m:[float(delta[:,j].mean()),*ci[:,j]] for j,m in enumerate(metrics)})
    out['comparisons'][arms[i]+' minus '+arms[ref]]={
       'all':compare(np.ones(64,dtype=bool)),
       'both_lost':compare((v[:,ref,0]+v[:,i,0])==0)}
for arm in ('deny','balanced'):
    actions=[r['events'] for r in rows if r['arm']==arm]
    events=[e for game in actions for e in game if arm=='balanced' or e[0]=='built']
    out['arms'][arm]['committed_settlements']=len(events)
    out['arms'][arm]['games_with_commitment']=sum(any(arm=='balanced' or e[0]=='built' for e in game) for game in actions)
(root/'summary.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(out['arms'],indent=2))
for k,c in out['comparisons'].items():
 print(k,c['all'], 'shared losses',c['both_lost']['n'],c['both_lost']['deltas']['vp'])
