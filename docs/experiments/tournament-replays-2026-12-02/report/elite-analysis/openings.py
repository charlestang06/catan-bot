"""Validate two public snapshots using the standard pointy-hex lattice and setup rules."""

from collections import Counter, defaultdict
from itertools import chain
from hashlib import sha256
import json


SNAKE = (1, 2, 3, 4, 4, 3, 2, 1)
CORNERS = ((0, -2), (1, -1), (1, 1), (0, 2), (-1, 1), (-1, -1))
RESOURCES = ('wood', 'brick', 'sheep', 'wheat', 'ore')
TERRAIN = Counter(wood=4, brick=3, sheep=4, wheat=4, ore=3, desert=1)
NUMBERS = Counter([0, 2, 12] + [n for n in (3, 4, 5, 6, 8, 9, 10, 11) for _ in range(2)])
CENTERS = {(2*q+r, 3*r) for r in range(-2, 3) for q in range(max(-2, -r-2), min(2, -r+2)+1)}
COSTS = {'road': Counter(wood=1, brick=1), 'settlement': Counter(wood=1, brick=1, sheep=1, wheat=1),
         'city': Counter(wheat=2, ore=3), 'development': Counter(sheep=1, wheat=1, ore=1)}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def point(xy):
    require(isinstance(xy, (tuple, list)) and len(xy) == 2 and all(type(n) is int for n in xy), 'invalid coordinate')
    return tuple(xy)


def geometry(data):
    tiles = data['tiles']
    centers = [point(t[:2]) for t in tiles]
    require(len(centers) == 19 and set(centers) == CENTERS, 'nonstandard terrain centers')
    require(Counter(t[2] for t in tiles) == TERRAIN, 'terrain multiplicities')
    require(Counter(t[3] for t in tiles) == NUMBERS and all((t[2] == 'desert') == (t[3] == 0) for t in tiles), 'number tokens')
    ordered = sorted(tiles, key=lambda t: (t[1], t[0]))
    faces = defaultdict(list)
    edge_tiles = Counter()
    for i, (x,y,_,_) in enumerate(ordered):
        ring = [(x+dx,y+dy) for dx,dy in CORNERS]
        for j,v in enumerate(ring):
            faces[v].append(i)
            edge_tiles[tuple(sorted((v,ring[(j+1)%6])))] += 1
    neighbors = defaultdict(set)
    midpoints = {}
    for a,b in edge_tiles:
        midpoints[(a[0]+b[0],a[1]+b[1])] = (a,b)
        neighbors[a].add(b)
        neighbors[b].add(a)
    require(len(faces) == 54 and len(midpoints) == len(edge_tiles) == 72, 'standard geometry cardinality')
    port_vertices = {}
    ports = []
    for resource,a,b in data['ports']:
        edge = tuple(sorted((point(a),point(b))))
        require(edge_tiles[edge] == 1 and not set(edge).intersection(port_vertices), 'invalid or overlapping port')
        ports.append((resource,edge))
        for v in edge:
            port_vertices[v] = resource
    require(Counter(p for p,_ in ports) == Counter([*RESOURCES, 'generic','generic','generic','generic']), 'nonstandard ports')
    return ordered, faces, neighbors, midpoints, ports, port_vertices


def board_fingerprints(board):
    tiles,_,_,_,ports,_=board
    layouts=[]
    maps=[]
    for reflected in (False,True):
        for turns in range(6):
            def transform(v):
                x,y=v
                if reflected:
                    x=-x
                for _ in range(turns):
                    x,y=(x-y)//2,(3*x+y)//2
                return (x,y)
            tile_key=sorted((transform((x,y)),r,n) for x,y,r,n in tiles)
            port_key=sorted((r,sorted(transform(v) for v in edge)) for r,edge in ports)
            layouts.append(json.dumps(tile_key,separators=(',',':')))
            maps.append(json.dumps([tile_key,port_key],separators=(',',':')))
    return {'terrain_numbers':sha256(min(layouts).encode()).hexdigest(),
            'terrain_numbers_ports':sha256(min(maps).encode()).hexdigest()}


def snapshot(data, n):
    require(data['at'] == n*2, 'snapshot step')
    def pieces(group, prefix):
        items = [(item[0],point(item[1:])) for item in data[group]]
        require(all(key.startswith(prefix) and len(key)>len(prefix) for key,_ in items), 'unexpected piece type/color')
        ans = {(key[len(prefix):],v) for key,v in items}
        require(len({v for _,v in ans}) == len(items) == n, 'piece/snapshot cardinality')
        return ans
    return pieces('buildings', 'settlement-def-'), pieces('roads', 'road-def-')


def valid_seat(seat):
    return type(seat) is int and 1 <= seat <= 4


def setup_log(events):
    split = next((i for i,e in enumerate(events) if e and e[0] == 'roll'), None)
    require(split is not None, 'first roll missing')
    cursor = 0
    for i,seat in enumerate(SNAKE):
        for kind in ('settlement','road'):
            require(cursor<split and events[cursor]==['build',seat,kind] and valid_seat(events[cursor][1]),
                    'setup build log seat/type/order')
            cursor+=1
            if kind=='settlement' and i>=4:
                while cursor<split and events[cursor][0]=='production_or_grant':
                    require(valid_seat(events[cursor][1]) and events[cursor][1]==seat, 'setup grant out of turn')
                    cursor+=1
        require(cursor<split and events[cursor]==['end',seat] and valid_seat(events[cursor][1]), 'setup end-turn seat/order')
        cursor+=1
    require(cursor==split, 'unresolved events between setup and first roll')
    return split


def projected_draft(row):
    first = snapshot(row['firstFour'],4)
    full = snapshot(row['allEight'],8)
    stages = []
    for f,a in zip(first,full):
        colors = {c for c,_ in f}
        require(len(colors)==4 and f.issubset(a), 'initial four pieces or prefix changed')
        diff = a-f
        require({c for c,_ in diff}==colors and len(diff)==4, 'second-piece color multiplicity')
        stages.append((dict(f),dict(diff)))
    colors = set(stages[0][0])
    require(set(stages[1][0])==colors, 'road/building color disagreement')
    supplied=row.get('pieceColors')
    require(isinstance(supplied,list) and len(supplied)==4, 'seat colors unavailable')
    known = [c for c in supplied if c in colors]
    require(len(known) == len(set(known)), 'non-unique actor colors')
    unknown = [i for i,c in enumerate(supplied) if c not in colors]
    require(len(unknown)<=1, 'multiple unresolved actor colors')
    seat_colors = list(supplied)
    if unknown:
        seat_colors[unknown[0]] = (colors-set(known)).pop()
    return [(seat,stages[0][i//4][seat_colors[seat-1]],stages[1][i//4][seat_colors[seat-1]])
            for i,seat in enumerate(SNAKE)], ('one_by_elimination' if unknown else 'all_direct')


def log_grants(events):
    result = defaultdict(Counter)
    for e in events:
        if e[0] == 'production_or_grant':
            require(len(e)>=3 and valid_seat(e[1]) and all(r in RESOURCES for r in e[2:]), 'unresolved grant row')
            result[e[1]].update(e[2:])
    return result


def first_recipe(events,seat):
    """First observed normal-cost build/purchase. Road Building grants up to two free roads."""
    free_roads = 0
    for e in events:
        if len(e)<2:
            continue
        if e[0] in ('build','buy_dev','play_dev') and not valid_seat(e[1]):
            return None
        if e[1]!=seat:
            continue
        if e[0]=='end':
            free_roads=0
        elif e[0]=='play_dev' and e[2]=='road_building':
            free_roads=2
        elif e[0]=='build' and e[2]=='road' and free_roads:
            free_roads-=1
        elif e[0]=='buy_dev':
            return 'development'
        elif e[0]=='build':
            return e[2] if e[2] in COSTS else None
    return None


def cmp(a,b):
    return 'more' if a>b else 'fewer' if a<b else 'same'


def reachable_maritime_hands(grant, ports):
    """A solo base-game bank/port exchange spends >=2 units for 1, so this search is finite."""
    initial=tuple(grant[r] for r in RESOURCES)
    reached={initial}
    pending=[initial]
    while pending:
        hand=pending.pop()
        for i,resource in enumerate(RESOURCES):
            ratio=2 if resource in ports else 3 if 'generic' in ports else 4
            if hand[i]<ratio:
                continue
            for j in range(len(RESOURCES)):
                if i==j:
                    continue
                new=list(hand)
                new[i]-=ratio
                new[j]+=1
                new=tuple(new)
                if new not in reached:
                    reached.add(new)
                    pending.append(new)
    return [Counter(dict(zip(RESOURCES,values))) for values in reached]


def seat_four(picks, events):
    first,second = picks[3],picks[4]
    a,b = Counter(first['resources']),Counter(second['resources'])
    deficits = {kind:[sum((cost-a).values()),sum((cost-b).values())] for kind,cost in COSTS.items()}
    target = first_recipe(events,4)
    ports={p['port'] for p in (first,second) if p['port']}
    hands=[reachable_maritime_hands(g,ports) for g in (a,b)]
    maritime={kind:[min(sum((cost-hand).values()) for hand in side) for side in hands] for kind,cost in COSTS.items()}
    nearest = [min(d[i] for d in deficits.values()) for i in (0,1)]
    return dict(actual_grant=b, reverse_grant=a, card_count_second_vs_first=cmp(sum(b.values()),sum(a.values())),
                first_paid_recipe=target, deficits_if_reversed_then_actual=deficits,
                maritime_deficits_if_reversed_then_actual=maritime,
                maritime_missing_for_first_paid_second_vs_first=(cmp(*reversed(maritime[target])) if target else None),
                missing_for_first_paid_second_vs_first=(cmp(*reversed(deficits[target])) if target else None),
                missing_for_nearest_second_vs_first=cmp(*reversed(nearest)),
                pip_sum_second_vs_first=cmp(second['pips'],first['pips']))


def validate_draft(row, board):
    tiles,faces,neighbors,midpoints,_,port_vertices = board
    draft,mapping = projected_draft(row)
    used, blocked = set(),set()
    picks = []
    for seat,v,m in draft:
        require(v in faces and v not in blocked, 'illegal settlement or distance rule')
        require(m in midpoints and m not in used and v in midpoints[m], 'illegal/mismatched setup road')
        adjacent = faces[v]
        grant = [tiles[i][2] for i in adjacent if tiles[i][2] != 'desert']
        pips = sum(6-abs(7-tiles[i][3]) for i in adjacent if tiles[i][2] != 'desert')
        legal_roads = [p for p,ends in midpoints.items() if v in ends and p not in used]
        picks.append(dict(seat=seat, vertex=v, road=m, adjacent_tiles=adjacent,
                          resources=grant, pips=pips, port=port_vertices.get(v),
                          legal_settlements=len(faces)-len(blocked),legal_roads=len(legal_roads)))
        blocked.update({v,*neighbors[v]})
        used.add(m)
    return picks,mapping


def compare_fixture(fixture, board, picks):
    tiles,_,_,_,ports,_ = board
    old_terrain=[(resource.lower(),token) for resource,token in chain.from_iterable(fixture['rows'])]
    old_ports={(p['resource'].lower() if p['resource'] else 'generic',tuple(sorted(map(tuple,p['vertices'])))) for p in fixture['ports']}
    return dict(terrain_numbers=old_terrain==[(t[2],t[3]) for t in tiles],port_types_and_edges=old_ports==set(ports),
                actor_node_road_and_adjacent_tiles=len(picks)==len(fixture['picks'])==8 and all(
                    (p['seat'],p['vertex'],p['road'],p['adjacent_tiles'])==
                    (s['seat'],tuple(s['vertex_xy']),tuple(s['road_doubled_midpoint']),s['adjacent_tiles'])
                    for p,s in zip(picks,fixture['picks'])))


def inspect_opening(row,fixture=None):
    result={'id':row['id'], 'eligible':{},'errors':{}}
    def checked(feature, fn):
        try:
            value=fn()
        except (ValueError, KeyError, IndexError, TypeError) as e:
            result['eligible'][feature]=False
            result['errors'][feature]=str(e)
            return None
        result['eligible'][feature]=True
        return value
    board=checked('standard_board',lambda:geometry(row['board']))
    if board is not None:
        result['board_fingerprints']=board_fingerprints(board)
    prefix=checked('snake_log',lambda:setup_log(row['events']))
    if board is not None:
        draft=checked('spatial_draft',lambda:validate_draft(row,board))
    else:
        draft=None
    result['eligible']['ordered_legal_opening']=prefix is not None and draft is not None
    if draft is None:
        return result
    picks,mapping=draft
    result['seat_color_mapping']=mapping
    if prefix is None:
        return result
    result['picks']=picks
    if fixture is not None:
        result['native_fixture']=compare_fixture(fixture,board,picks)
        require(all(result['native_fixture'].values()),'native hand-audited D1 fixture mismatch')
    grants=checked('grant_log',lambda:log_grants(row['events'][:prefix]))
    wire_matches=grants is not None and all(grants[p['seat']]==Counter(p['resources']) for p in picks[4:])
    result['eligible']['grants_agree']=wire_matches
    if wire_matches:
        result['seat_four']=seat_four(picks,row['events'][prefix:])
    return result
