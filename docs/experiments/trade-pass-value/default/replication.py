"""Bind an additional always-run replication to the original default panel."""
import json
from freeze import HERE, OLDER, PROTOCOL, digest, runtime, encode, corrected_game, layout_hash, seed


def freeze_replication():
    config = json.loads((HERE/"replication-protocol.json").read_bytes())
    assert digest(HERE/"boards.json") == config["parent_boards_sha256"]
    previous = [json.loads((HERE/"boards.json").read_bytes())["boards"]]
    for name in ("trade-build-value/gameplay/boards.json","trade-build-value/intervention/manifest.json",
                 "trade-scorer-replay/boards.json","trade-scorer-replay/price-ablation/boards.json"):
        previous.append(json.loads((OLDER/name).read_bytes())["boards"])
    seen = {r["layout"] for g in previous for r in g.values()}
    ids = {int(i) for g in previous for i in g}
    boards = {}
    for board in range(config["first"],config["first"]+config["boards"]):
        layout = layout_hash(corrected_game(cache_observations=True).reset(board).board)
        assert board not in ids and layout not in seen
        seen.add(layout)
        roles = ["v6"]*3 if board % 2 == 0 else ["v6","ore_wheat_sheep","port"]
        slots = []
        for seat in config["seats"]:
            shift = (seat+board)%3
            slots.append(dict(seat=seat,chance=seed(PROTOCOL["chance_namespace"],board,seat),
                              clockwise=roles[shift:]+roles[:shift]))
        boards[board] = dict(panel=config["panel"],layout=layout,slots=slots)
    return dict(protocol_sha256=digest(HERE/"replication-protocol.json"),runtime=runtime(),boards=boards)


if __name__ == "__main__":
    data = encode(freeze_replication()) + b"\n"
    path = HERE/"replication-boards.json"
    if path.exists() and path.read_bytes() != data:
        raise ValueError("prospective replication differs")
    path.write_bytes(data)
    print(digest(path))
