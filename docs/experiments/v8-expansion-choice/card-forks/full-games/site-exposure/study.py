"""Read a rival's public settlement access at each of the 49 original card-first roots."""

import gzip
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from colonist_rl.settlement_sites import connected_settlement_sites

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import run as screen


def access(view, target):
    neighbors = {n for edge in view.board.edges if target in edge for n in edge if n != target}
    assert neighbors
    rivals = []
    for player in view.players:
        if player.player_id == view.player_id or not player.settlements_left:
            continue
        sites = set(connected_settlement_sites(view.board, view.buildings, view.roads, player.player_id))
        adjacent = sorted(sites & neighbors)
        if target in sites or adjacent:
            rivals.append({"seat": player.player_id, "exact": target in sites, "adjacent": adjacent})
    return rivals


def replay(row):
    d, = row["challenger"]["decisions"]
    stock, card = row["first_divergence"]
    captured = []

    class RootTape(screen.ChanceTape):
        def step(self, driver, view, action):
            if view.context.version == d["version"]:
                assert stock[:4] == card[:4] == [d["version"], view.context.turn_number, view.player_id, "act"]
                assert action.kind == card[4]["kind"] == "BUY_DEVELOPMENT_CARD"
                target = d["stock"]["target"]
                assert stock[4]["kind"] == "BUILD_SETTLEMENT" and stock[4]["target"] == target
                assert any(a.kind == "BUILD_SETTLEMENT" and a.target == target for a in view.legal_actions)
                captured.append(access(view, target))
            return super().step(driver, view, action)

    with patch.object(screen.arena, "ChanceTape", RootTape):
        actual, events = screen.arena.run_game(row, "challenger")
    assert screen.arena.encode(actual) == screen.arena.encode(row["challenger"])
    root_actions = [event for event in events if event[:4] == card[:4]]
    assert screen.arena.encode(root_actions) == screen.arena.encode([card]) and len(captured) == 1
    return {
        "board": row["board"], "seat": row["seat"], "turn": d["turn"], "version": d["version"],
        "target": d["stock"]["target"], "rival_access": captured[0],
        "site_outcome": row["after_purchase"]["site"]["status"],
        "win_delta": int(actual["winner"] == row["seat"]) - int(row["stock"]["winner"] == row["seat"]),
    }


def main():
    raw = gzip.decompress((HERE.parent / "games.jsonl.gz").read_bytes())
    lock = json.loads((HERE.parent / "freeze.json").read_bytes())
    assert screen.identity() == lock["sources"]
    assert screen.arena.sha(raw) == json.loads((HERE.parent / "summary.json").read_bytes())["journal_sha256"]
    rows = [json.loads(line) for line in raw.splitlines()]
    screen.verify(rows, lock["schedule"])
    changed = [row for row in rows if row["challenger"]["decisions"]]
    assert len(changed) == 49
    with (
        screen._single_thread_environment(),
        ProcessPoolExecutor(4, initializer=screen._configure_worker) as pool,
    ):
        roots = list(pool.map(replay, changed))
    summary = {}
    for exposed in (False, True):
        group = [r for r in roots if bool(r["rival_access"]) == exposed]
        summary["exposed" if exposed else "unexposed"] = {
            "roots": len(group), "site_outcomes": dict(Counter(r["site_outcome"] for r in group)),
            "gained_wins": sum(r["win_delta"] == 1 for r in group),
            "lost_wins": sum(r["win_delta"] == -1 for r in group),
        }
    screen.arena.dump(HERE / "results.json", {
        "parent_journal_sha256": screen.arena.sha(raw), "summary": summary, "roots": roots,
    })
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
