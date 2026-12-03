"""Reserve independent recipient-model layouts, lineup assignments and chance."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "games"))
from freeze import corrected_game, encode, layout_hash, old_layouts, runtime, seed, sha

PANELS = dict(fit=(199205000,48),validation=(199205048,16),smoke=(199206900,2),
              pilot=(199206000,8),confirmation=(199207000,256),adoption=(199208000,96))


def freeze():
    main = json.loads((HERE.parent/"games/boards.json").read_bytes())
    adopted = json.loads((HERE.parent/"adoption/boards.json").read_bytes())
    assert runtime()==main["native"]
    seen=old_layouts() | {s["layout"] for s in main["boards"].values()} | {s["layout"] for s in adopted["boards"]}
    rows={}
    for panel,(start,n) in PANELS.items():
        for i in range(n):
            board=start+i
            layout=layout_hash(corrected_game().reset(board).board)
            assert layout not in seen
            seen.add(layout)
            seats=[(i//2)%4] if panel in ("fit","validation") else list(range(4))
            slots=[]
            for seat in seats:
                rivals=["v7"]*3 if board%2==0 else ["v7","ore_wheat_sheep","port"]
                shift=(board+seat)%3
                roles=["partner"]*3 if panel=="adoption" else rivals[shift:]+rivals[:shift]
                slots.append(dict(seat=seat,clockwise=roles,chance=seed(199205993,board,seat)))
            rows[board]=dict(layout=layout,panel=panel,slots=slots)
    return dict(native_commit=main["native"]["commit"],boards=rows)


if __name__=="__main__":
    content=encode(freeze())+b"\n"
    p=HERE/"boards.json"
    if p.exists():
        assert p.read_bytes()==content
    else:
        p.write_bytes(content)
    print(sha(content))
