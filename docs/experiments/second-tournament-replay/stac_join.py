"""Align JSettlers SOC wire messages to source SQL state snapshots, one turn at a time."""
import re


SOC=re.compile(r':(SOC\w+):([^\n]*)')
KIND_ROLL={3.0,7.0,9.1}


def messages(log):
    events=[]
    for line_no,line in enumerate(log.splitlines(),1):
        m=SOC.search(line)
        if not m:
            continue
        kind,payload=m.groups()
        fields=dict(s.split('=',1) for s in payload.split('|') if '=' in s)
        events.append((line_no,kind,fields,payload))
    return events


def anchors(events):
    prior=None
    groups=[]
    for event in events:
        line,kind,f,payload=event
        if kind=='SOCTurn':
            groups.append({'seat':int(f['playerNumber']),'lines':[],'anchors':[]})
        if not groups:
            prior=event
            continue
        g=groups[-1]
        g['lines'].append(event)
        types=None
        if kind=='SOCTurn':
            types={2.0}
        elif kind=='SOCGameTextMsg' and f.get('nickname')=='Server':
            t=f.get('text','')
            if 'traded' in t: types={1.0}
            elif 'gets' in t: types={3.0}
            elif 'will move the robber' in t: types=KIND_ROLL
            elif 'stole a resource' in t: types={6.0}
            elif 'You monopolized' in t: types={9.2}
            elif 'received' in t: types={9.3}
            elif 'bought a development card' in t: types={8.0}
            elif 'has won the game' in t: types={10.0}
        elif kind=='SOCGameState':
            types={50:{3.0},40:{9.4},51:{5.0}}.get(int(f['state']))
        elif kind=='SOCPutPiece' and prior and prior[1]=='SOCGameTextMsg' and prior[2].get('nickname')=='Server' and ' built a ' in prior[2].get('text',''):
            types={{'0':4.1,'1':4.2,'2':4.3}[f['pieceType']]}
        if types is not None:
            g['anchors'].append((line,types))
        prior=event
    return groups


def sql_groups(actions,states):
    groups=[]
    for row in sorted(actions,key=lambda a:int(a[0])):
        aid,typ,prev,nxt,_=row
        typ=round(float(typ),1)
        if typ==2.0:
            groups.append({'seat':int(states[nxt][9]) if nxt in states else None,'anchors':[]})
        if groups:
            groups[-1]['anchors'].append((typ,prev,nxt))
    return groups


def paired_groups(events,actions,states):
    raw=anchors(events);sql=sql_groups(actions,states)
    if len(raw)!=len(sql) or [g['seat'] for g in raw]!=[g['seat'] for g in sql]:
        raise ValueError('raw and SQL turn count/seat sequences disagree')
    for i,(g,h) in enumerate(zip(raw,sql)):
        a=g['anchors'];b=h['anchors']
        if len(a)!=len(b) or any(typ not in types for (_,types),(typ,_,_) in zip(a,b)):
            yield i,g,None
            continue
        yield i,g,{line:(prev,nxt,typ) for (line,_),(typ,prev,nxt) in zip(a,b)}


def basket(payload,marker):
    field=re.search(r'(?:^|\|)'+marker+r'=clay=(\d+)\|ore=(\d+)\|sheep=(\d+)\|wheat=(\d+)\|wood=(\d+)\|unknown=(\d+)',payload)
    if not field:return None
    clay,ore,sheep,wheat,wood,unknown=map(int,field.groups())
    return None if unknown else (wood,clay,sheep,wheat,ore)
