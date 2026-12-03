"""Export public, SQL-native STAC trajectories and allowlisted numeric wire events."""
from __future__ import annotations
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import zipfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PREVIOUS = REPO/"docs/experiments"
sys.path.insert(0,str(PREVIOUS/"tournament-replays-2026-12-02/report/stac"))
sys.path.insert(0,str(PREVIOUS/"second-tournament-replay"))
from audit_stac import (LAYOUT, RAW_PIPS, SQL_SHA, SQL_URL, ZIP_SHA, ZIP_URL, ints,
                        raw_draft, read_copy_tables, source, sql_pieces, valid_draft)
from stac_board import decode_board
from stac_join import basket, messages, paired_groups

ACTION_TYPES = {1.0:"trade_bank_or_domestic",2.0:"turn_boundary",3.0:"roll_or_roll_resolution",
                4.0:"build",4.1:"build_road",4.2:"build_settlement",4.3:"build_city",
                5.0:"move_robber",6.0:"choose_victim_or_resolve_robbery",7.0:"discard",
                8.0:"buy_development",9.0:"play_development",9.1:"play_knight",9.2:"play_monopoly",
                9.3:"play_year_of_plenty",9.4:"play_road_building",10.0:"win_marker"}
WIRE_KINDS = {"SOCMakeOffer","SOCAcceptOffer","SOCRejectOffer","SOCClearOffer"}
SAFE_RAW_ID = re.compile(r"(?:pilot\d+|s[12]-practice\d+|s[12]-league[0-9M]+-game\d+)\Z")


def json_bytes(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def write_rows(folder,name,rows):
    raw = b"".join(json_bytes(x)+b"\n" for x in rows)
    compressed = gzip.compress(raw,compresslevel=9,mtime=0)
    (folder/name).write_bytes(compressed)
    return {"rows":len(rows),"uncompressed_sha256":hashlib.sha256(raw).hexdigest(),
            "sha256":hashlib.sha256(compressed).hexdigest(),"bytes":len(compressed)}


def board_fields(key):
    board,nodes,edges,hexes=decode_board(*key,numbers="dice")
    inv={v:k for k,v in nodes.items()}
    structure={"nodes":[[k,*board.vertices[v]] for k,v in sorted(nodes.items())],
        "edges":[[k,inv[board.edges[v][0]],inv[board.edges[v][1]]] for k,v in sorted(edges.items())],
        "land_hexes":[[k,board.tiles[t].q,board.tiles[t].r,*[inv[v] for v in board.tile_vertices[t]]]
                      for k,t in sorted(hexes.items())]}
    return structure,{"hex_layout":key[0],"number_layout":key[1],
        "land":[[h,board.tiles[t].resource,board.tiles[t].number] for h,t in sorted(hexes.items())],
        "ports":[[inv[p.vertices[0]],inv[p.vertices[1]],p.resource,p.ratio] for p in board.ports],
        "layout_sha256":hashlib.sha256(json_bytes(key)).hexdigest()}


def sql_game(gid,states,actions):
    layout={(ints(r[2]),ints(r[3])) for r in states}
    if len(layout)!=1:
        raise ValueError(f"changing layout in SQL game {gid}")
    key,=layout
    index={int(r[0]):r for r in states}
    if len(index)!=len(states):
        raise ValueError("duplicate state")
    seat_set={s for row in states for _,_,s in sql_pieces(row)}
    seats=sorted(seat_set)
    draft=[]
    states_out=[]
    checks=Counter()
    for sid,row in sorted(index.items()):
        pp=json.loads(row[13].replace("{","[").replace("}","]"))
        pieces=sorted(sql_pieces(row))
        devs=[pp[s][5]-pp[s][11]-pp[s][16] for s in seats]
        played=sum(pp[s][17]+sum(pp[s][38:41]) for s in seats)
        deck_ok=(min(devs)>=0 and sum(devs)+int(row[6])+played==25)
        if not deck_ok:
            checks["development_counts_withheld_on_deck_mismatch"]+=1
        players=[]
        for i,s in enumerate(seats):
            p=pp[s]
            if min(p[18:24])<0 or p[23]!=0:
                resources=None
                checks["resource_count_withheld"]+=1
            else:
                resources=sum(p[18:24])
            points=sum(k for k,_,who in pieces if who==s) + 2*(p[3]+p[4])
            if points!=p[1]:
                raise ValueError("scoreboard disagrees with pieces and awards")
            players.append([s,p[1],resources,devs[i] if deck_ok else None,p[17],p[3],p[4],*p[35:38]])
        states_out.append({"game_id":gid,"state_id":sid,"phase":int(row[5]),"deck_size":int(row[6]),
            "dice_sum":int(row[7]),"starting_seat":int(row[8]),"source_current_seat":int(row[9]),
            "turn_owner_played_dev":row[10]=="t","robber_hex":int(row[4]),
            "players":players,"pieces":pieces})
    actions_out=[]
    for aid,kind,before,after,_ in sorted(actions,key=lambda a:int(a[0])):
        b,a,k=int(before),int(after),round(float(kind),1)
        before_ok,after_ok=b in index,a in index
        checks["both_state_ids_resolve"]+=before_ok and after_ok
        if k not in ACTION_TYPES:
            raise ValueError("unknown SQL action type")
        actions_out.append({"game_id":gid,"action_id":int(aid),"source_type":k,"kind":ACTION_TYPES[k],
            "before_state_id":b,"before_present":before_ok,"after_state_id":a,"after_present":after_ok})
        if before_ok and after_ok and int(index[b][5]) in (5,6,10,11) and k in (4.1,4.2):
            added=sql_pieces(index[a])-sql_pieces(index[b])
            if len(added)!=1:
                raise ValueError("missing setup target")
            piece,coord,actor=next(iter(added))
            draft.append((actor,piece,coord))
    if not valid_draft(draft) or {seat for seat,_,_ in draft}!=seat_set:
        raise ValueError("source setup or seat map inconsistent")
    return key,seats,draft,states_out,actions_out,dict(checks)


def wire_rows(gid,events,states,actions):
    # Keep only a preceding SQL anchor in a fully aligned source turn. Full
    # period/actor/anchor consistency is still weaker than a validated menu.
    anchors={}
    aligned=0
    try:
        all_groups=list(paired_groups(events,actions,states))
    except (ValueError,KeyError,IndexError):
        all_groups=[]
    for _,group,mapping in all_groups:
        if mapping is None:
            continue
        aligned+=1
        latest=None
        for i,_,_,_ in group["lines"]:
            if latest in states:
                anchors[i]=int(latest)
            if i in mapping:
                latest=mapping[i][1]
    result=[]
    for pos,(line,k,f,payload) in enumerate(events):
        if k not in WIRE_KINDS:
            continue
        rec={"game_id":gid,"wire_line":line,"message":k,"prior_sql_anchor":anchors.get(line)}
        if k=="SOCMakeOffer":
            flags=f["to"].split(",")
            if not all(x in ("true","false") for x in flags):
                raise ValueError("bad recipient mask")
            echo=None
            if pos>=2:
                earlier,prev=events[pos-2:pos]
                if earlier[1]==k and earlier[3]==payload and prev[1]=="SOCGameTextMsg" and prev[2].get("nickname")=="Server" and "made an offer" in prev[2].get("text",""):
                    echo=earlier[0]
            rec.update(proposer=int(f["from"]),recipients=[n for n,x in enumerate(flags) if x=="true"],
                       give=basket(payload,"give"),receive=basket(payload,"get"),confirmed_offer_echo_of=echo)
        elif k=="SOCAcceptOffer":
            rec.update(responder=int(f["accepting"]),offering_seat=int(f["offering"]))
        elif k=="SOCRejectOffer":
            rec["responder"]=int(f["playerNumber"])
        else:
            rec["cleared_seat"]=int(f["playerNumber"])
        result.append(rec)
    return result,aligned


def run(source_dir,output):
    database,archive=source_dir/"stac-human.sql",source_dir/"stac-situated-2018-05-04.zip"
    sources={"game_database":source(database,SQL_URL,SQL_SHA),"situated_corpus":source(archive,ZIP_URL,ZIP_SHA)}
    tables=read_copy_tables(database)
    states,actions,wire=[],[],[]
    games={}
    topology=None
    layout_index={}
    drafts={}
    for game in sorted(tables["games"],key=lambda r:int(r[0])):
        gid=int(game[0])
        key,seats,draft,ss,aa,checks=sql_game(gid,tables["obsgamestates_"+str(gid)],tables["gameactions_"+str(gid)])
        if key in layout_index:
            raise ValueError("ambiguous SQL board crosswalk")
        shape,fields=board_fields(key)
        if topology is None:
            topology=shape
        if topology!=shape:
            raise ValueError("topology differs from original standard board")
        drafts[gid]=draft
        layout_index[key]=gid
        games[gid]={"game_id":gid,"seats":seats,**fields,"wire_archive_id":None,"wire_setup_agrees":None,
                    "state_rows":len(ss),"action_rows":len(aa),"wire_trade_rows":0,"checks":checks}
        states.extend(ss)
        actions.extend(aa)
    with zipfile.ZipFile(archive) as z:
        for file in sorted(n for n in z.namelist() if n.endswith(".soclog")):
            raw_id=PurePosixPath(file).parts[4]
            if not SAFE_RAW_ID.fullmatch(raw_id):
                raise ValueError("unexpected source ID; review before exporting")
            events=messages(z.read(file).decode(errors="replace"))
            keys=set()
            for _,k,_,payload in events:
                if k=="SOCBoardLayout":
                    h,n=LAYOUT.search(payload).groups()
                    keys.add((ints(h),tuple(RAW_PIPS[v] for v in ints(n))))
            hits={layout_index[key] for key in keys if key in layout_index}
            if len(hits)!=1:
                raise ValueError("failed unique source-board crosswalk")
            gid,=hits
            record=games[gid]
            if record["wire_archive_id"] is not None:
                raise ValueError("duplicate linked raw log")
            db_states={r[0]:r for r in tables["obsgamestates_"+str(gid)]}
            trades,aligned=wire_rows(gid,events,db_states,tables["gameactions_"+str(gid)])
            record.update(wire_archive_id=raw_id,wire_setup_agrees=raw_draft([(k,p) for _,k,_,p in events])==drafts[gid],
                          unmatched_extra_wire_layouts=sum(k not in layout_index for k in keys),
                          wire_trade_rows=len(trades),wire_fully_aligned_turn_groups=aligned)
            wire.extend(trades)
    output.mkdir(parents=True,exist_ok=True)
    (output/"topology.json").write_bytes(json_bytes(topology)+b"\n")
    files={name:write_rows(output,name,rows) for name,rows in
           (("games.jsonl.gz",list(games.values())),("public-states.jsonl.gz",states),
            ("actions.jsonl.gz",actions),("wire-trades.jsonl.gz",sorted(wire,key=lambda x:(x["game_id"],x["wire_line"]))))}
    files["topology.json"]={"sha256":hashlib.sha256((output/"topology.json").read_bytes()).hexdigest()}
    counts={"games":len(games),"boards":len(layout_index),"games_by_seat_count":dict(Counter(len(g["seats"]) for g in games.values())),
            "wire_games":sum(g["wire_archive_id"] is not None for g in games.values()),
            "crosswalk_exact_setup":sum(g["wire_setup_agrees"] is True for g in games.values()),
            "wire_counts":dict(Counter(r["message"] for r in wire)),
            "wire_makes_with_confirmed_echo_signature":sum(r.get("confirmed_offer_echo_of") is not None for r in wire),
            "wire_trade_messages_with_prior_sql_anchor":sum(r["prior_sql_anchor"] is not None for r in wire),
            "states":len(states),"actions":len(actions),
            "actions_with_both_source_endpoints":sum(r["before_present"] and r["after_present"] for r in actions),
            "states_with_development_counts_withheld":sum(g["checks"].get("development_counts_withheld_on_deck_mismatch",0) for g in games.values()),
            "resource_totals_withheld":sum(g["checks"].get("resource_count_withheld",0) for g in games.values())}
    manifest={"version":1,"sources":sources,"counts":counts,"files":files}
    (output/"manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
    print(json.dumps(counts,sort_keys=True))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source-dir",type=Path,default=PREVIOUS/"tournament-replays-2026-12-02/data")
    p.add_argument("--out",type=Path,default=HERE)
    args=p.parse_args()
    run(args.source_dir,args.out)
