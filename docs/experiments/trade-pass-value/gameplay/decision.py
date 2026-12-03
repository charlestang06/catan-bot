"""Follow both players' public actions after the first withheld, accepted fallback."""
import gzip
import json
from unittest.mock import patch

from games import BOOK, HERE, play, write_file
from continuations import Chance
from trial import PAID


def first_accepted():
    with gzip.open(HERE/"confirmation/cases.jsonl.gz","rt") as stream:
        for line in stream:
            row = json.loads(line)
            d = row["first_differences"].get("gate_vs_learned")
            if d and d["accepted"]:
                return row,d
    return None


def observed_actions(row,d,arm):
    board,actor,turn,recipient = row["board"],row["seat"],d["turn"],d["offer"]["recipient"]
    spec=BOOK["boards"][str(board)]
    slot=next(s for s in spec["slots"] if s["seat"] == actor)
    recipient_turn = None
    actions={"proposer_same_turn":[], "recipient_next_turn":[]}
    parent=Chance.step
    def step(tape,env,view,action):
        nonlocal recipient_turn
        c=view.context
        if c.turn_number == turn and c.actor == actor and c.turn_owner == actor and c.has_rolled:
            group="proposer_same_turn"
        elif c.turn_number > turn and c.actor == recipient and c.turn_owner == recipient:
            if recipient_turn is None:
                recipient_turn = c.turn_number
            group="recipient_next_turn" if c.turn_number == recipient_turn else None
        else:
            group=None
        if group:
            record=dict(turn=c.turn_number,kind=action.kind)
            if action.target is not None:
                record["target"]=action.target
            if action.kind in PAID:
                record["paid"]=not bool(c.free_roads)
            if any(action.give) or any(action.receive):
                record.update(give=action.give,receive=action.receive)
            actions[group].append(record)
        return parent(tape,env,view,action)
    with patch.object(Chance,"step",step):
        game=play(board,spec,slot,arm)
    target=row["arms"][arm]
    assert game["trace"]==target["trace"] and game["winner"]==target["winner"]
    return dict(**actions,recipient_turn=recipient_turn,winner=game["winner"],trace=game["trace"])


if __name__ == "__main__":
    pair=first_accepted()
    out={"selection":"First confirmation assignment in frozen order where gate withheld and the recipient accepted the paired learned offer."}
    if pair:
        row,d=pair
        out.update(board=row["board"],seat=row["seat"],clockwise=row["clockwise"],slot_chance=row["chance"],
                   **{k:v for k,v in d.items() if k!="observation"})
        out["outcomes"]={n:observed_actions(row,d,n) for n in ("gate","learned")}
    write_file(HERE/"confirmation/decision.json",(json.dumps(out,indent=2)+"\n").encode())
    print(out.get("board"),out.get("turn"))
