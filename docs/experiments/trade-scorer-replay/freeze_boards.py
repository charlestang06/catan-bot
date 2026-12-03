"""Seal actual public boards and all seat/lineup/chance assignments before evaluation."""
import hashlib
import json
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'second-tournament-replay'))
from continuations import identity, layout_hash, seed
from colonist_rl.simulator import corrected_game


def manifest():
    p=json.loads((HERE/'protocol.json').read_bytes())
    assert hashlib.sha256((HERE.parents[2]/'datasets/stac-decisions-v1/split.json').read_bytes()).hexdigest()==p['human_split_sha256']
    game=p['gameplay']
    boards={}
    for panel in ('smoke','screen','confirmation'):
        seeds=game['smoke_boards'] if panel=='smoke' else range(game[panel]['first_board'],game[panel]['first_board']+game[panel]['boards'])
        for board in seeds:
            env=corrected_game(cache_observations=True)
            public=env.reset(board).board
            lineup=['planner' if board%2 else 'heuristic','ore_wheat_sheep','port']
            slots=[]
            for seat in game['seats']:
                offset=(board+seat)%3
                slots.append(dict(seat=seat,clockwise=lineup[offset:]+lineup[:offset],chance=seed(game['chance_namespace'],board,seat)))
            assert str(board) not in boards
            boards[str(board)]=dict(panel=panel,layout=layout_hash(public),slots=slots)
    assert len({r['layout'] for r in boards.values()})==len(boards)
    return {'protocol_sha256':hashlib.sha256((HERE/'protocol.json').read_bytes()).hexdigest(),'baseline':identity(),'boards':boards}


if __name__=='__main__':
    new=json.dumps(manifest(),indent=2)+'\n'
    path=HERE/'boards.json'
    if path.exists() and path.read_text()!=new:
        raise ValueError('Frozen board manifest differs')
    path.write_text(new)
