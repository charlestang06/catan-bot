"""Play one further scoring purchase from the original terminal forecast when feasible."""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import study
from route_value import TerminalRoute, history

from colonist_rl.planner.immediate_turn_win import immediate_win_action
from tools.fast_paired_study import _configure_worker, _single_thread_environment


class ThirdPoint(TerminalRoute):
    def __init__(self):
        super().__init__()
        self.exact = None
        self.tail = None
        self.started = None
        self.starting_score = None
        self.receipts = []
        self.stopped = False

    def act(self, view):
        stock = super().act(view)
        if not self.root or self.stopped:
            return stock
        ctx = view.context
        if (
            ctx.kind != "PLAY_TURN"
            or ctx.turn_owner != view.player_id
            or not ctx.has_rolled
            or ctx.offer
            or ctx.free_roads
        ):
            return stock
        key = (stock.kind, stock.target)
        if self.exact is None:
            self.exact = list(self.root["steps"])
        if self.exact:
            if self.exact[0] == key:
                self.exact.pop(0)
            return stock
        if self.started is None:
            if ctx.turn_number > self.root["turn"] + 12:
                self.stopped = True
                return stock
            if view.own_victory_points < self.root["own"] + 2:
                return stock
            self.tail = list(self.root["selected_projection"].get("continuation", ()))
            self.started = ctx.turn_number
            self.starting_score = view.own_victory_points
        if (
            not self.tail
            or ctx.turn_number > self.started + 8
            or view.own_victory_points > self.starting_score
            or max(p.victory_points for p in view.players if p.player_id != view.player_id) >= 9
            or self._finisher.certified_action is stock
            or immediate_win_action(view) is stock
        ):
            self.stopped = True
            return stock
        target = self.tail[0]
        match = next((a for a in view.legal_actions if (a.kind, a.target) == target), None)
        if match is None:
            if stock.kind in (*history.TYPES, "BUY_DEVELOPMENT_CARD"):
                self.stopped = True
            return stock
        self.tail.pop(0)
        self.receipts.append(
            {
                "version": ctx.version,
                "turn": ctx.turn_number,
                "move": target,
                "stock": key,
                "changed": stock is not match,
            }
        )
        return match


def play(job):
    slot, suffix, reference, root = job
    player = ThirdPoint()
    with patch.object(study, "actor", lambda mode: player):
        r, ev, _, _ = study.game(slot, "terminal", suffix)
    assert study.encode(r["root"]) == study.encode(root)
    changed = next((x for x in player.receipts if x["changed"]), None)
    assert (changed is None) == (r["trace"] == reference["trace"])
    scored = [
        e
        for e in ev
        if any(e[0] == x["version"] and e[4] > player.starting_score for x in player.receipts)
    ]
    return {
        "board": slot["board"],
        "seat": slot["seat"],
        "suffix": suffix[1] if suffix else None,
        "field": slot["field"],
        "selected_state_reached": player.started is not None,
        "purchases": player.receipts,
        "extra_project_scored": bool(scored),
        "terminal_win": reference["winner"] == slot["seat"],
        "third_win": r["winner"] == slot["seat"],
        "trace": r["trace"],
        "points": r["points"],
        "turn": r["turn"],
    }


def jobs():
    archived = json.loads((study.HERE / "archive-case.json").read_bytes())
    first = [r for r in study.read("screen") if r["terminal"]["root"]][:4]
    forks = [
        json.loads(s)
        for s in gzip.decompress((study.HERE / "forks.jsonl.gz").read_bytes()).splitlines()
    ]
    result = []
    for r in [archived, *first, *forks]:
        slot = {k: r[k] for k in ("board", "seat", "field", "layout", "chance")}
        suffix = (r["fork_version"], r["suffix_chance"]) if "suffix_chance" in r else None
        result.append((slot, suffix, r["terminal"], r["terminal"]["root"]))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("run", "check", "lock"))
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    here = study.HERE
    source = {
        name: study.sha((here / name).read_bytes())
        for name in ("THIRD-POINT.md", "third_point.py", "freeze.json")
    }
    freeze = here / "third-point-freeze.json"
    if args.phase == "lock":
        assert not freeze.exists()
        study.ARENA["dump"](freeze, source)
        return
    assert source == json.loads(freeze.read_bytes())
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
    ):
        rows = list(pool.map(play, jobs()))
    target = here / "third-point.json"
    if args.phase == "run":
        study.ARENA["dump"](target, rows)
    else:
        assert study.encode(rows) == study.encode(json.loads(target.read_bytes()))
    print(
        [
            (r["board"], r["selected_state_reached"], len(r["purchases"]), r["third_win"])
            for r in rows
        ]
    )


if __name__ == "__main__":
    main()
