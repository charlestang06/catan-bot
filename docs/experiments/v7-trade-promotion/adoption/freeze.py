"""Reserve the all-adopters table before seeing which trade policy qualifies."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "games"))
from freeze import corrected_game, encode, layout_hash, old_layouts, runtime, seed, sha


def freeze():
    primary = HERE.parent / "games/boards.json"
    book = json.loads(primary.read_bytes())
    assert book["native"] == runtime()
    seen = old_layouts() | {b["layout"] for b in book["boards"].values()}
    boards = []
    for number in range(199204000, 199204096):
        layout = layout_hash(corrected_game().reset(number).board)
        assert layout not in seen
        seen.add(layout)
        slots = [dict(seat=seat, chance=seed(199204993, number, seat)) for seat in range(4)]
        boards.append(dict(board=number, layout=layout, slots=slots))
    return dict(primary_sha256=sha(primary.read_bytes()), boards=boards)


if __name__ == "__main__":
    content = encode(freeze()) + b"\n"
    path = HERE / "boards.json"
    if path.exists():
        assert path.read_bytes() == content
    else:
        path.write_bytes(content)
    print(sha(content))
