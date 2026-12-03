"""Translate original four-player SOCBoard coordinates into the public Catan board.

Geometry, port slots, terrain types and facings follow SOCBoard.java at
https://github.com/sorinMD/StacSettlers/blob/8185c5e8fb3d8feee5557e83d398423d92d9cc38/src/soc/game/SOCBoard.java .
Raw SOCBoardLayout messages use compact token codes; the human.sql derivative
stores the actual dice values and zero on sea/desert. All map keys are integers.
"""

from collections import Counter
from dataclasses import replace

from colonist_rl.board import BoardSpec, Port


TERRAIN=("DESERT","BRICK","ORE","SHEEP","WHEAT","WOOD")
HEX_ROWS=((0x17,4),(0x15,5),(0x13,6),(0x11,7),(0x31,6),(0x51,5),(0x71,4))
NODES=(0x01,0x12,0x21,0x10,-0x01,-0x10)
PORTS=((0,0x27,3),(2,0x5A,4),(8,0x9C,4),(21,0xCC,5),(32,0xC9,6),
       (35,0xA5,6),(33,0x72,1),(22,0x42,2),(9,0x24,2))
WIRE_DICE={-1:0,0:2,1:3,2:4,3:5,4:6,5:8,6:9,7:10,8:11,9:12}


def check(condition,reason):
    if not condition:
        raise ValueError("invalid original four-player SOCBoard: "+reason)


def edge_nodes(coord):
    if ((coord>>4)+(coord&15))%2==0:
        return coord+1,coord+0x10
    return coord,coord+0x11


def decode_board(hex_layout,number_layout,robber_hex=None,*,numbers="wire"):
    """Return BoardSpec, node->vertex ID, edge->edge ID and land hex->tile ID."""
    check(len(hex_layout)==len(number_layout)==37,"37-element layout required")
    check(all(type(i) is int for i in (*hex_layout,*number_layout)),"integer terrain/number vectors required")
    check(numbers in ("wire","dice"),"numbers must select wire or dice")
    if numbers=="wire":
        check(all(n in WIRE_DICE for n in number_layout),"unknown wire token code")
        pips=[WIRE_DICE[n] for n in number_layout]
    else:
        pips=list(number_layout)
    # initHexIDtoNumAux enumerates the 37 hexes row-major, with sea around all five land rows.
    all_hex=[start+0x22*i for start,length in HEX_ROWS for i in range(length)]
    land=[i for i,t in enumerate(hex_layout) if 0<=t<=5]
    cursor=0
    expected=[]
    for row,(_,width) in enumerate(HEX_ROWS):
        if 0<row<6:
            expected.extend(range(cursor+1,cursor+width-1))
        cursor+=width
    check(land==expected,"land/sea mask differs from standard board")
    check(all((pips[i] in (2,3,4,5,6,8,9,10,11,12)) if 1<=hex_layout[i]<=5 else pips[i]==0
              for i in range(37)),"token on water/desert or invalid land token")
    coords=[(q,r) for r in range(-2,3) for q in range(max(-2,-r-2),min(2,-r+2)+1)]
    board=BoardSpec.from_hexes(coords,[TERRAIN[hex_layout[i]] for i in land],[pips[i] for i in land])
    check(Counter(t.resource for t in board.tiles)==Counter(WOOD=4,BRICK=3,SHEEP=4,WHEAT=4,ORE=3,DESERT=1),
          "incorrect terrain multiplicities")
    check(Counter(t.number for t in board.tiles)==Counter((0,2,12,3,3,4,4,5,5,6,6,8,8,9,9,10,10,11,11)),
          "incorrect dice token multiplicities")
    hexes={all_hex[i]:slot for slot,i in enumerate(land)}
    if robber_hex is not None:
        check(type(robber_hex) is int and robber_hex in hexes,"robber is outside the land graph")
    nodes={}
    for hex_coord,tile_id in hexes.items():
        for offset,vertex in zip(NODES,board.tile_vertices[tile_id],strict=True):
            n=hex_coord+offset
            check(nodes.setdefault(n,vertex)==vertex,"inconsistent neighboring hex node")
    check(len(nodes)==len(set(nodes.values()))==54,"node bijection")
    by_endpoints={tuple(pair):i for i,pair in enumerate(board.edges)}
    edges={}
    for coord in range(256):
        a,b=edge_nodes(coord)
        if a in nodes and b in nodes:
            pair=tuple(sorted((nodes[a],nodes[b])))
            if pair in by_endpoints:
                edges[coord]=by_endpoints[pair]
    check(len(edges)==len(set(edges.values()))==72,"edge bijection")
    ports=[]
    coast=Counter(e for tile in board.tile_edges for e in tile)
    port_slots={slot for slot,_,_ in PORTS}
    for i in range(37):
        if i not in land and i not in port_slots:
            check(hex_layout[i]==6,"unexpected sea or port tile")
    for slot,coord,expected_facing in PORTS:
        value=hex_layout[slot]
        if 7<=value<=12:
            resource=None
            facing=value-6
        else:
            resource_key=value&15
            check(value>=16 and 1<=resource_key<=5,"invalid resource-specific port encoding")
            resource=TERRAIN[resource_key]
            facing=value>>4
        check(facing==expected_facing and coord in edges and coast[edges[coord]]==1,"incorrect port facing or shoreline")
        ports.append(Port(board.edges[edges[coord]],resource,3 if resource is None else 2))
    check(len({v for p in ports for v in p.vertices})==18 and
          Counter(p.resource for p in ports)==Counter({None:4,**dict.fromkeys(TERRAIN[1:],1)}),"port multiplicities")
    return replace(board,ports=tuple(ports)),nodes,edges,hexes
