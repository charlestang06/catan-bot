"""Force a single alternate steal at each hindsight-identified last-turn robber disagreement."""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from types import ModuleType
from unittest.mock import patch

from audit import ARENA, HERE, archived, pack

from colonist_rl.planner.robber_policy import score_robber_actions
from tools.fast_paired_study import _configure_worker, _single_thread_environment


def targets(archive, replays):
    original = {r["board"]: r for r in archive}
    for row in replays:
        seat, winner = row["seat"], row["winner"]
        if seat == winner:
            continue
        for r in row["last_robber"]:
            if winner in r["legal_victims"] and r["victim"] != winner:
                yield original[row["board"]], r, winner
                break


def fork(job):
    row, decision, winner = job
    slot = {k: row[k] for k in ("board", "seat", "field", "chance", "layout")}
    seat = slot["seat"]
    changes = []
    run = ARENA["run_game"]

    class ChangeVictim(ARENA["PlannerPolicy"]):
        def act(self, view):
            stock = super().act(view)
            if view.player_id != seat or view.context.version != decision["version"]:
                return stock
            assert view.context.turn_owner == seat and view.context.turn_number == decision["turn"]
            assert stock.kind == "MOVE_ROBBER"
            assert (stock.target, stock.partner) == (decision["tile"], decision["victim"])
            candidates = [(a, s) for a, s in score_robber_actions(view) if a.partner == winner]
            alternate = max(candidates, key=lambda t: (t[0].target == stock.target, t[1]))[0]
            changes.append([alternate.target, alternate.partner])
            return alternate

    stub = ModuleType("candidate")
    stub.ExpansionChoicePlanner = None
    with patch.dict("sys.modules", {"candidate": stub}):
        stock, original_events = run(slot, "stock")
        with patch.dict(run.__globals__, {"PlannerPolicy": ChangeVictim}):
            alternate, changed_events = run(slot, "stock")
    assert pack(stock) == pack(row["stock"])
    assert len(changes) == 1
    divergence = next(i for i, (a, b) in enumerate(zip(original_events, changed_events)) if a != b)
    original, changed = original_events[divergence], changed_events[divergence]
    assert original[:4] == changed[:4] == [decision["version"], decision["turn"], seat, "act"]
    assert [changed[4]["target"], changed[4]["partner"]] == changes[0]
    assert stock["deck"] == alternate["deck"]
    assert all(a == b for a, b in zip(stock["rolls"], alternate["rolls"]))
    assert stock["turn"] < decision["turn"] + 4
    another_focal_turn = any(
        e[3] == "act" and e[2] == seat and e[1] == decision["turn"] + 4 for e in changed_events
    )
    return {
        **slot,
        "decision": decision,
        "changed_hex": changes[0][0],
        "changed_victim": changes[0][1],
        "original_winner": winner,
        "original_terminal_turn": stock["turn"],
        "changed_winner": alternate["winner"],
        "changed_points": alternate["points"],
        "changed_terminal_turn": alternate["turn"],
        "changed_trace": alternate["trace"],
        "focal_acted_next_turn": another_focal_turn,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    args = parser.parse_args()
    archive = archived()
    replays = list(
        map(json.loads, gzip.decompress((HERE / "turns.jsonl.gz").read_bytes()).splitlines())
    )
    jobs = list(targets(archive, replays))
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(3, initializer=_configure_worker) as pool,
    ):
        branches = list(pool.map(fork, jobs))
    result = HERE / "forks.json"
    if args.mode == "run":
        result.write_text(json.dumps(branches, indent=2) + "\n")
    else:
        assert json.loads(result.read_text()) == branches
    for row in branches:
        print(
            row["board"],
            "seat",
            row["seat"],
            "root",
            row["decision"]["turn"],
            "winner",
            row["original_winner"],
            "=>",
            row["changed_winner"],
            "next turn",
            row["focal_acted_next_turn"],
        )
