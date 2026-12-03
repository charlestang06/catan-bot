"""Check stored public roots, forced sequences, and paired outcomes."""

import hashlib
import itertools
import json
import random
import sys
from pathlib import Path
from types import SimpleNamespace

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import Action, Building, PublicPlayer
from study import PANELS, ceiling, independent_size, summarize


def verify_matching():
    randomizer = random.Random(169370)
    for _ in range(100):
        neighbors = [set() for _ in range(8)]
        for a, b in itertools.product(range(4), range(4, 8)):
            if randomizer.random() < .5:
                neighbors[a].add(b)
                neighbors[b].add(a)
        nodes = {v for v in range(8) if randomizer.random() < .8}
        expected = max(
            size for size in range(len(nodes) + 1)
            for subset in itertools.combinations(nodes, size)
            if all(not neighbors[v] & set(subset) for v in subset)
        )
        assert independent_size(nodes, neighbors) == expected


def verify_ceiling():
    view = SimpleNamespace(
        player_id=0,
        players=(PublicPlayer(0, 1, 0, 0, settlements_left=4),),
        buildings=(Building(0, 0),),
        roads=(),
        board=SimpleNamespace(vertices=range(9), edges=tuple((i, i + 1) for i in range(8))),
        own_victory_points=1,
    )
    proof = ceiling(view)
    assert (proof["compatible_sites"], proof["buildings"], proof["with_known"]) == (4, 9, 9)
    view.buildings += (Building(8, 1),)
    view.own_victory_points += 1
    proof = ceiling(view)
    assert (proof["compatible_sites"], proof["buildings"], proof["with_known"]) == (3, 8, 9)


def verify_panel(path):
    journal = (path / "cases.jsonl").read_bytes()
    rows = [json.loads(line) for line in journal.splitlines()]
    assert [(r["board"], r["seat"]) for r in rows] == list(
        itertools.product(PANELS[path.name], range(4))
    )
    summary = json.loads((path / "summary.json").read_text())
    assert summary.pop("journal_sha256") == hashlib.sha256(journal).hexdigest()
    assert summary == summarize(rows)
    arms = 0
    for row in rows:
        for key, case in row["captured"].items():
            view = view_from_dict(case["public_observation"])
            assert view.player_id == row["seat"] and ceiling(view) == case["proof"]
            assert row["counts"][key] > 0
            assert len(set(case["seeds"])) == 2
            assert case["rule"] == ("buy" if case["proof"]["with_known"] == 9 else case["incumbent"])
            for arm, sequence in case["routes"].items():
                assert Action(**sequence[0]) in view.legal_actions
                assert len(case["games"][arm]) == 2
                for game in case["games"][arm]:
                    assert game["same_turn"][:len(sequence)] == sequence
                    assert game["won"] == (game["winner"] == row["seat"])
                    arms += 1
    print(path.name, len(rows), "assignments,", arms, "terminal arms verified")


if __name__ == "__main__":
    verify_matching()
    verify_ceiling()
    for argument in sys.argv[1:]:
        verify_panel(Path(argument))
