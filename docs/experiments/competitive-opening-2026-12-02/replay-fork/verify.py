"""Validate case coverage, chance and exact public actions; report repeatability."""
from collections import Counter
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent
A=json.loads((ROOT.parent/'brazil-2024-final-audit.json').read_text())
P=json.loads((ROOT/'protocol.json').read_text())
for role, rot, tapes in (('smoke',(0,),[P['smoke_domain']]),('evaluation',(0,1,2),P['evaluation_domains'])):
    rows=[json.loads(f.read_text()) for f in sorted((ROOT/role/'cases').glob('*.json'))]
    assert len(rows)==len({(r['prefix'],r['rotation'],r['domain']) for r in rows})==2*len(rot)*len(tapes)
    assert {(r['prefix'],r['rotation'],r['domain']) for r in rows}=={(p,k,d) for p in (0,1) for k in rot for d in tapes}
    shared_rolls=0
    wins=Counter()
    for r in rows:
        base,expert=(r[k] for k in ('recipe','published'))
        seed=198772000+r['rotation']
        tape=int.from_bytes(hashlib.blake2b(f"{seed}:{r['domain']}:1".encode(),digest_size=8).digest())
        assert base['tape_seed']==expert['tape_seed']==tape
        n=min(len(base['rolls']),len(expert['rolls']))
        assert n and base['rolls'][:n]==expert['rolls'][:n]
        shared_rolls+=n
        caio=A['player_sites_and_roads'][0]['site_and_road_ids'][r['prefix']]
        assert base['setup'][:2]==expert['setup'][:2]==[[0,'BUILD_INITIAL_SETTLEMENT',caio[0]],[0,'BUILD_INITIAL_ROAD',caio[1]]]
        cond=next(x for x in A['conditional_roots'] if x['caio_first_vertex']==caio[0] and x['felipe_settlement_number']==1)
        assert expert['setup'][2][-1]==cond['chosen_vertex'] and base['setup'][2][-1] in cond['recipe_full_legal_menu']['recipe_top_vertices']
        for side,g in (('recipe',base),('published',expert)):
            assert g['winner'] in range(4) and g['won']==(g['winner']==1)
            assert not g['won'] or g['focal_vp']>=10
            wins[r['prefix'],r['rotation'],side]+=g['won']
    print(role, len(rows),'pairs;',shared_rolls,'coupled roll slots')
    for p in (0,1):
        print('Caio prefix',p,[(k,wins[p,k,'recipe'],wins[p,k,'published']) for k in rot])
