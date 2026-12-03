import gzip
import json
from argparse import Namespace

import pytest

from tools.hexn_upstream import RULES, audit_games, ppo_flags


@pytest.mark.parametrize("profile,embargo_flag", [("paper", False), ("current", True)])
def test_frozen_duel_rules_and_compatible_trade_flags(tmp_path, profile, embargo_flag):
    settings = Namespace(
        profile=profile,
        device="cpu",
        seed=17,
        collect_workers=1,
        games_per_iteration=8,
        lanes=8,
        iterations=2,
        minibatch=256,
        micro_batch=64,
    )
    flags = ppo_flags(settings, tmp_path)
    law = json.loads(flags[flags.index("--rules-mix") + 1])
    assert law == {"presets": [{"weight": 1, "players": 2, **RULES, "board_mode": "spiral"}]}
    assert flags[flags.index("--max-offers") + 1] == "0"
    assert ("--learner-no-trade" in flags) == embargo_flag
    assert flags[flags.index("--checkpoint-dir") + 1] == str(tmp_path)


def test_archive_distinguishes_a_win_from_both_kinds_of_unfinished_game(tmp_path):
    archive = tmp_path / "games.jsonl.gz"
    rows = []
    for index, (winner, turn_limit, action_limit) in enumerate(
        [(1, False, False), (None, True, False), (None, False, True)], start=4
    ):
        rows.append(
            {
                "index": index,
                "seed": 17,
                "players": 2,
                "outcome": {
                    "points": [6, 15 if winner == 1 else 9],
                    "winner": winner,
                    "exhausted": turn_limit,
                    "truncated": action_limit,
                    "trades": 0,
                },
                "record": {"rules": RULES, "trades": [], "winner": winner},
            }
        )
    with gzip.open(archive, "wt") as output:
        for row in rows:
            output.write(json.dumps(row) + "\n")
    counts = audit_games(archive, seed=17, start=4)
    assert counts["games"] == 3
    assert counts["wins_by_seat"] == [0, 1]
    assert counts["turn_limit"] == counts["action_limit"] == 1
    with pytest.raises(ValueError, match="identity"):
        audit_games(archive, seed=17, start=0)
