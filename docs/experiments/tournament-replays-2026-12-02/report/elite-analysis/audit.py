"""Audit public D1 exports offline; preserve one trajectory per tournament game."""

import argparse
from collections import Counter, defaultdict
import hashlib
import gzip
import json
from pathlib import Path
from statistics import median

from events import analyze_events, summarize_events
from openings import inspect_opening
from road_options import analyze_roads, summarize_roads


FIXTURE_ID = '-NrqMyIjUkStdkp6r89N'


def same_spatial_read(a,b):
    return all(a.get(k)==b.get(k) for k in ('board','firstFour','allEight'))


def load(path,manifest=None):
    if path.is_dir():
        if manifest is None:
            raise ValueError('Directory input requires --catalog FILE')
        catalog=json.loads(manifest.read_text())
        if not isinstance(catalog,dict) or not isinstance(catalog.get('games'),list):
            raise ValueError('Catalog needs a games array with id and scores for each game')
        catalog.setdefault('source',None)
        catalog_ids={g['id'] for g in catalog['games']}
        documents=[json.dumps(catalog,separators=(',',':')).encode()]
        for item in sorted(path.glob('*.json')):
            if item.stem in catalog_ids:
                doc=json.loads(item.read_bytes())
                if doc.get('id')!=item.stem:
                    raise ValueError('Replay document ID disagrees with its filename')
                documents.append(json.dumps(doc,separators=(',',':')).encode())
        content=b'\n'.join(documents)+b'\n'
    else:
        content=path.read_bytes()
        if content.startswith(b'\x1f\x8b'):
            content=gzip.decompress(content)
    catalogs=[]
    games=defaultdict(list)
    other=Counter()
    lines=content.splitlines()
    partial_tail=False
    for i,line in enumerate(lines,1):
        if not line.strip():
            continue
        try:
            row=json.loads(line)
        except json.JSONDecodeError:
            if i==len(lines) and not content.endswith(b'\n'):
                partial_tail=True
                break
            raise
        if 'games' in row:
            catalogs.append(row)
        elif 'id' in row and 'board' in row and 'events' in row:
            games[row['id']].append(row)
        else:
            other.update(row.keys())
    if not catalogs or any(r['games']!=catalogs[0]['games'] for r in catalogs):
        raise ValueError('Missing or inconsistent tournament catalog')
    catalog=catalogs[0]
    catalog_games={r['id']:r.get('scores') for r in catalog['games']}
    if len(catalog_games)!=len(catalog['games']) or set(games)-catalog_games.keys():
        raise ValueError('Duplicate catalog IDs or out-of-catalog games')
    conflicts=[]
    selected={}
    for gid,reads in games.items():
        if not all(same_spatial_read(r,reads[-1]) for r in reads):
            conflicts.append(gid)
            continue
        selected[gid]=reads[-1]
    return catalog_games, selected, {
        'sha256':hashlib.sha256(content).hexdigest(),'catalog_source':catalog.get('source'),
        'partial_final_record_ignored':partial_tail,'catalog_ids':len(catalog_games),'unique_game_ids_seen':len(games),
        'retained_unique_games':len(selected), 'recaptured_game_ids':sorted(g for g,rs in games.items() if len(rs)>1),
        'extra_capture_rows':sum(len(rs)-1 for rs in games.values()),'conflicting_spatial_recaptures':sorted(conflicts),
        'catalog_ids_without_game':sorted(set(catalog_games)-games.keys()), 'metadata_keys':other,
    }


def opening_summary(games):
    eligibility=defaultdict(Counter)
    reasons=defaultdict(Counter)
    examples={}
    mapping=Counter()
    grant=Counter()
    nearest=Counter()
    paid=Counter()
    maritime=Counter()
    paid_by_type=defaultdict(Counter)
    pips=Counter()
    winners=Counter()
    by_seat={str(i):defaultdict(list) for i in range(1,5)}
    for g in games:
        if g['catalog_score_and_winner_agree']:
            winners[g['events']['outcome']['winner_seat']]+=1
        o=g['opening']
        for k,v in o['eligible'].items():
            eligibility[k]['pass' if v else 'fail']+=1
        for k,v in o['errors'].items():
            reasons[k][v]+=1
        if o.get('seat_color_mapping'):
            mapping[o['seat_color_mapping']]+=1
        if 'picks' in o:
            for i,p in enumerate(o['picks']):
                d=by_seat[str(p['seat'])]
                d['second_pips' if i>=4 else 'first_pips'].append(p['pips'])
                d['second_legal_settlement_count' if i>=4 else 'first_legal_settlement_count'].append(p['legal_settlements'])
                d['second_port' if i>=4 else 'first_port'].append(p['port'] is not None)
                if i>=4:
                    d['second_cards'].append(len(p['resources']))
        s=o.get('seat_four')
        if s:
            card=s['card_count_second_vs_first']
            grant[card]+=1
            pips[s['pip_sum_second_vs_first']]+=1
            nearest[s['missing_for_nearest_second_vs_first']]+=1
            decision=s['missing_for_first_paid_second_vs_first']
            if decision:
                paid[decision]+=1
                maritime[s['maritime_missing_for_first_paid_second_vs_first']]+=1
                paid_by_type[s['first_paid_recipe']][decision]+=1
            for key in (f'card_count/{card}',f'first_paid_missing/{decision}' if decision else None):
                if key and key not in examples:
                    examples[key]={'id':g['id'],'seat':4,'actual_grant':s['actual_grant'],'reversed_grant':s['reverse_grant'],
                                   'first_paid_recipe':s['first_paid_recipe'], 'missing_if_reversed_then_actual':
                                   s['deficits_if_reversed_then_actual'].get(s['first_paid_recipe'])}
    board_groups=defaultdict(lambda:defaultdict(list))
    for game in games:
        for k,h in game['opening'].get('board_fingerprints',{}).items():
            board_groups[k][h].append(game['id'])
    boards={k:{'unique_maps':len(v),'repeated_map_game_ids':[group for _,group in sorted(v.items()) if len(group)>1]}
            for k,v in board_groups.items()}
    for group in eligibility.values():
        group['not_evaluable']=len(games)-sum(group.values())
    seat_stats={k:{f:{'n':len(v),'median':median(v),'mean':round(sum(v)/len(v),3)} for f,v in d.items()} for k,d in by_seat.items()}
    return {'dihedral_board_groups':boards,'feature_games':eligibility,'fail_reasons':reasons,'seat_color_source':mapping,
            'spatial_picks':8*sum('picks' in g['opening'] for g in games), 'setup_by_seat':seat_stats,
            'winner_seats_catalog_checked':winners, 'seat_four':{
                'card_count_actual_vs_reverse':grant,'site_pips_actual_second_vs_first':pips,
                'missing_for_nearest_recipe_actual_vs_reverse':nearest,
                'missing_for_first_paid_recipe_actual_vs_reverse':paid,
                'maritime_missing_for_first_paid_recipe_actual_vs_reverse':maritime,
                'first_paid_recipe_by_comparison':paid_by_type,'examples':examples}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('facts',type=Path,help='Saved JSONL transfer, including tournament catalog')
    parser.add_argument('--catalog',type=Path,help='Catalog JSON when facts is a directory of standalone collector files')
    parser.add_argument('--fixture',type=Path,required=True,help='Independent native hand-audited D1 replay.json')
    parser.add_argument('--out',type=Path,required=True,help='Directory to write summary.json and per_game.jsonl')
    args=parser.parse_args()
    catalog,data,inputs=load(args.facts,args.catalog)
    fixture=json.loads(args.fixture.read_text())
    if not fixture['source'].endswith('/'+FIXTURE_ID):
        raise ValueError('Expected the published D1 hand-audited fixture')
    games=[]
    for gid,row in sorted(data.items()):
        opening=inspect_opening(row, fixture if gid==FIXTURE_ID else None)
        event_metrics=analyze_events(row)
        scores=list(event_metrics['outcome']['scores_by_seat'].values())
        compare_scores=isinstance(catalog[gid],list) and sorted(scores)==sorted(catalog[gid]) and event_metrics['outcome']['winner_agrees_with_scores']
        games.append({'id':gid,'catalog_score_and_winner_agree':compare_scores,'opening':opening,'events':event_metrics,
                      'first_road_options':analyze_roads(row,opening['picks']) if 'picks' in opening else None,
                      'viewer_node_minus_retained_rows':row['rawEventNodes']-len(row['events']) if isinstance(row.get('rawEventNodes'),int) else None})
    fixture_record=next((g['opening'].get('native_fixture') for g in games if g['id']==FIXTURE_ID),None)
    summary={'input':inputs,'native_fixture':{'id':FIXTURE_ID,'comparison':fixture_record},'opening':opening_summary(games),
             'road_options':summarize_roads(g['first_road_options'] for g in games if g['first_road_options'] is not None),
             'event_summary':summarize_events(g['events'] for g in games),
             'viewer_node_minus_retained_rows_histogram':Counter(str(g['viewer_node_minus_retained_rows']) for g in games),
             'all_retained_event_rows':sum(len(row['events']) for row in data.values()),
             'all_build_rows_by_kind':Counter(e[2] for row in data.values() for e in row['events'] if e[0]=='build'),
             'post_setup_event_rows':sum(sum(g['events']['events'].values()) for g in games),
             'catalog_outcome_verified_games':sum(g['catalog_score_and_winner_agree'] for g in games)}
    args.out.mkdir(parents=True,exist_ok=True)
    # Both outputs built from one frozen byte buffer. Replace only after each serialization finishes.
    for name,content in [('summary.json',json.dumps(summary,sort_keys=True,indent=2)+'\n'),
                         ('per_game.jsonl',''.join(json.dumps(g,sort_keys=True,separators=(',',':'))+'\n' for g in games))]:
        staged=args.out/('.'+name+'.tmp')
        staged.write_text(content)
        staged.replace(args.out/name)
    print(f"{len(games)} unique games, {summary['opening']['spatial_picks']} validated settlement choices; results in {args.out}")


if __name__=='__main__':
    main()
