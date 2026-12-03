"""Check game splits, source hashes, actor-only observations and label/menu consistency."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
from itertools import zip_longest

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import Action, TradeOffer
from colonist_rl.trades import validate_trade_offer

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2]/"datasets/stac-decisions-v1"
SPLIT_DIGEST = "a985bf8614f078d82cea25eebc519430a6425f9301a07c6a27dc140936b7af15"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def same_file(path, rebuilt):
    if rebuilt and path.read_bytes() != (rebuilt/path.name).read_bytes():
        raise ValueError(f"non-identical deterministic rebuild of {path}")


def verify(rebuild):
    assert digest(DATA/"split.json") == SPLIT_DIGEST
    spec = json.loads((DATA/"split.json").read_text())
    games = spec["development"] + spec["development_fixture_only"] + spec["holdout"]
    assert len(games) == len(set(games)) == 13
    board_hashes = set()
    result = {}
    for split in ("development", "holdout"):
        folder = DATA/split
        rebuilt = rebuild/split if rebuild else None
        same_file(folder/"manifest.json", rebuilt)
        manifest = json.loads((folder/"manifest.json").read_text())
        counts = Counter()
        for row in manifest["games"]:
            assert row["board_sha256"] not in board_hashes
            board_hashes.add(row["board_sha256"])
        assert spec[split] == [g["game_id"] for g in manifest["games"]]
        for name, sha in manifest["file_sha256"].items():
            assert digest(folder/name) == sha
            same_file(folder/name, rebuilt)
        ids = set()
        with gzip.open(folder/"decisions.jsonl.gz", "rt") as ds, gzip.open(folder/"labels.jsonl.gz", "rt") as ys:
            for before, label in zip_longest(ds,ys):
                assert before is not None and label is not None
                d,y = json.loads(before),json.loads(label)
                assert d["id"] == y["id"] and d["id"] not in ids
                ids.add(d["id"])
                assert d["game_id"] in spec[split] and y["game_id"]==d["game_id"] and d["kind"]==y["kind"]
                v=view_from_dict(d["observation"])
                assert v.context.actor==v.player_id and sum(v.hand)==v.players[v.player_id].resource_count
                assert len(v.players)==4 and len({p.player_id for p in v.players})==4
                counts[d["kind"]]+=1
                if d["kind"]=='ordinary':
                    for name in ('human_action','planner_action'):
                        if y[name] is not None:
                            action=Action(**y[name])
                            assert action in v.legal_actions
                    if y["next_completed_domestic"] is True:
                        assert y["next_offer"] and y["human_action"] is None
                        assert validate_trade_offer(TradeOffer(**y["next_offer"]),v,v.context)
                    else:
                        assert y["next_offer"] is None
                elif d["kind"]=='proposal':
                    assert validate_trade_offer(TradeOffer(**y["human_offer"]),v,v.context)
                elif d["kind"]=='response':
                    assert isinstance(y["human_accept"],bool) and v.context.offer.recipient==v.player_id
                    assert set(a.kind for a in v.legal_actions)=={"ACCEPT_TRADE","REJECT_TRADE"}
                else:
                    raise ValueError(f"unknown row kind {d['kind']}")
                if y.get("reference_offer") is not None:
                    assert validate_trade_offer(TradeOffer(**y["reference_offer"]),v,v.context)
        assert len(ids)==manifest["rows"]
        result[split]=dict(counts)
    print("Verified byte-identical rebuild and label/observation joins" if rebuild else "Verified label/observation joins", result)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",type=Path)
    verify(parser.parse_args().rebuild)
