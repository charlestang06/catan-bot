"""Check award threshold, incumbency and exchange-rate definitions on a saved board."""

import gzip
import json
import runpy
from dataclasses import replace
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import DEVELOPMENT_CARDS

HERE = Path(__file__).resolve().parent
features = runpy.run_path(str(HERE / "strata.py"))["features"]


def test_knight_and_port_indicators():
    old = HERE.parents[1] / "v8-expansion-choice/card-forks/boards.jsonl.gz"
    with gzip.open(old, "rt") as src:
        row = next(r for r in map(json.loads, src) if r["board"] == 997431013)
    view = view_from_dict(row["observation"])
    assert features(view, 28)["improved_resources"] == ["SHEEP"]
    assert not features(view, 40)["improves_maritime"]  # already owns this brick harbor

    def award(played, held, incumbent=None):
        dev = list(view.development)
        dev[DEVELOPMENT_CARDS.index("KNIGHT")] = held
        played_by_seat = {incumbent: 3, view.player_id: played}
        players = tuple(
            replace(
                p,
                has_largest_army=p.player_id == incumbent,
                played_knights=played_by_seat.get(p.player_id, 0),
            )
            for p in view.players
        )
        return features(replace(view, players=players, development=tuple(dev)), 28)[
            "one_more_knight"
        ]

    assert award(1, 1) and not award(0, 1)
    assert not award(1, 1, incumbent=2) and award(1, 2, incumbent=2)
    assert not award(1, 3, incumbent=2) and not award(3, 0, incumbent=view.player_id)
