"""Verify and play late Year of Plenty continuations on archived natural decisions."""

import argparse
import gzip
import json
import runpy
from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, replace
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import RESOURCES, Action
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.public_turn_planner import _context_supported, _PublicContract
from colonist_rl.planner.race_to_ten import _as_intention, _PublicRace
from colonist_rl.planner.road_building_finish import find_road_building_finish
from colonist_rl.planner.turn_win_search import (
    _can_finish,
    _candidates,
    _Position,
    _project,
    search_turn_win,
)
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
PRIOR = runpy.run_path(str(HERE.parents[1] / "v8-mid-late-priorities/agent/audit.py"))
ARENA = PRIOR["ARENA"]
CARD = "PLAY_YEAR_OF_PLENTY"


def eligible(view):
    c = view.context
    return (
        c.kind == "PLAY_TURN"
        and c.has_rolled
        and c.turn_owner == view.player_id
        and not c.free_roads
        and c.offer is None
        and not c.has_played_development_card
        and 7 <= view.own_victory_points <= 9
        and any(a.kind == CARD for a in view.legal_actions)
    )


def winning_suffix(turn, card):
    s = turn.initial
    grant = tuple((card.resource, card.second_resource).count(r) for r in RESOURCES)
    if not 1 <= sum(grant) <= 2:
        return ()
    after = replace(
        s,
        hand=tuple(h + n for h, n in zip(s.hand, grant, strict=True)),
        bank_lower=tuple(max(0, h - n) for h, n in zip(s.bank_lower, grant, strict=True)),
        bank_upper=tuple(max(0, h - n) for h, n in zip(s.bank_upper, grant, strict=True)),
    )
    initial = _Position(after, turn.holder)
    frontier = deque([(initial, ())])
    seen = {initial}
    count = 0
    while frontier:
        before, path = frontier.popleft()
        if len(path) == 4 or not _can_finish(turn, before):
            continue
        for step in _candidates(turn, before.state):
            count += 1
            if count > 192:
                return ()
            nxt = _project(turn, before, step)
            if nxt is None or nxt in seen:
                continue
            steps = (*path, _as_intention(step))
            if turn.points(nxt.state, nxt.holder) >= turn.target:
                return steps
            seen.add(nxt)
            frontier.append((nxt, steps))
    return ()


def prove(view, stock=None):
    if not eligible(view) or not _context_supported(view):
        return ()
    try:
        turn = _PublicRace(view)
    except _PublicContract:
        return ()
    cards = [a for a in view.legal_actions if a.kind == CARD]
    cards.sort(key=lambda a: a != stock)
    for card in cards:
        steps = winning_suffix(turn, card)
        if steps:
            return (card, *steps)
    return ()


class Plenty(PlannerPolicy):
    def __init__(self):
        super().__init__()
        self.menus = 0
        self.turns = set()
        self.guarded = 0
        self.root = None
        self.pending = ()

    def propose(self, view):
        return None if self.pending else super().propose(view)

    def act(self, view):
        stock = super().act(view)
        if self.pending:
            assert (
                view.player_id == view.context.turn_owner
                and view.context.turn_number == self.root["turn"]
            )
            move = next(a for a in view.legal_actions if a == self.pending[0])
            self.pending = self.pending[1:]
            return move
        if self.root or not eligible(view):
            return stock
        self.menus += 1
        self.turns.add(view.context.turn_number)
        if (
            immediate_win_action(view)
            or self._finisher.certified_action is stock
            or find_road_building_finish(view)
            or search_turn_win(view).proof is not None
        ):
            self.guarded += 1
            return stock
        route = prove(view, stock)
        if not route:
            return stock
        self.root = {
            "turn": view.context.turn_number,
            "version": view.context.version,
            "own": view.own_victory_points,
            "stock": asdict(stock),
            "path": [asdict(a) for a in route],
        }
        self.pending = route[1:]
        return route[0]


def policy_digest():
    parts = [ARENA["_source_digest"](), ARENA["sha"](Path(__file__).read_bytes())]
    return ARENA["sha"](ARENA["encode"](parts))


def collect(original):
    slot = {k: original[k] for k in ("board", "seat", "field", "layout", "chance")}
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = None
    policy = Plenty()
    actors = iter((policy, PlannerPolicy(), PlannerPolicy(), PlannerPolicy()))
    run = ARENA["run_game"]
    with patch.dict("sys.modules", {"candidate": shim}):
        with patch.dict(run.__globals__, {"PlannerPolicy": lambda: next(actors)}):
            treatment, events = run(slot, "stock")
        stock = original["stock"]
        if policy.root is None:
            assert ARENA["encode"](stock) == ARENA["encode"](treatment), (
                slot["board"],
                "unmodified stock trace",
            )
        else:
            control, old = run(slot, "stock")
            assert ARENA["encode"](stock) == ARENA["encode"](control)
            assert (
                treatment["winner"] == slot["seat"] and treatment["turn"] == policy.root["turn"]
            ), (slot["board"], policy.root, treatment["winner"], treatment["turn"])
            assert control["deck"] == treatment["deck"] and all(
                a == b for a, b in zip(control["rolls"], treatment["rolls"])
            )
            version = policy.root["version"]
            assert [e for e in old if e[0] < version] == [e for e in events if e[0] < version]
            actual = [e[4] for e in events if e[0] >= version and e[3] == "act"]
            assert actual == policy.root["path"][: len(actual)] and actual, (
                slot["board"],
                policy.root,
                actual,
            )
    return {
        **slot,
        "menus": policy.menus,
        "turns": len(policy.turns),
        "guarded": policy.guarded,
        "root": policy.root,
        "stock_winner": stock["winner"],
        "winner": treatment["winner"],
        "stock_turn": stock["turn"],
        "turn": treatment["turn"],
        "stock_trace": stock["trace"],
        "trace": treatment["trace"],
    }


def stac():
    dataset = HERE.parents[3] / "datasets/stac-decisions-v1"
    rows = []
    for path in sorted(dataset.glob("*/decisions.jsonl.gz")):
        for r in map(json.loads, gzip.decompress(path.read_bytes()).splitlines()):
            if r["kind"] != "ordinary":
                continue
            raw = r["observation"]["observation"]
            if not any(a["kind"] == CARD for a in raw["legal_actions"]):
                continue
            v = view_from_dict(r["observation"])
            if eligible(v):
                route = prove(v)
                rows.append(
                    {
                        "split": path.parent.name,
                        "game": r["game_id"],
                        "frame": r["id"],
                        "turn": v.context.turn_number,
                        "points": v.own_victory_points,
                        "route": [asdict(a) for a in route],
                    }
                )
    return rows


def verify_port_example():
    # The existing turn-search fixture supplies a two-for-one sheep port. A
    # changed hand leaves the card and END_TURN as the only original root kinds.
    factory = runpy.run_path(str(HERE.parents[3] / "tests/test_turn_win_search.py"))["_view"]
    view = factory(bank=(6, 6, 9, 6, 7))
    card = Action(CARD, resource="SHEEP", second_resource="WHEAT")
    hand = (0, 0, 1, 0, 3)
    own = replace(view.players[0], resource_count=sum(hand), development_count=1)
    view = replace(
        view,
        players=(own, *view.players[1:]),
        hand=hand,
        development=(0, 1, 0, 0, 0),
        legal_actions=(card, Action("END_TURN")),
    )
    route = prove(view)
    assert [a.kind for a in route] == [CARD, "MARITIME_TRADE", "BUILD_CITY"]
    assert (
        route[0] is card
        and route[1].give == (0, 0, 2, 0, 0)
        and route[1].receive == (0, 0, 0, 1, 0)
    )
    assert route[-1].target == 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["run", "check", "replay"])
    p.add_argument("--workers", type=int, default=1)
    p.add_argument(
        "--checkpoint",
        type=Path,
        help="Optional directory of verified rows from this exact revision",
    )
    args = p.parse_args()
    verify_port_example()
    path = HERE / "boards.jsonl.gz"
    slots = PRIOR["archived"]()[64:160]
    if args.mode == "run":
        checkpoints = args.checkpoint
        if checkpoints:
            checkpoints.mkdir(parents=True, exist_ok=True)
            pin = checkpoints / "policy.sha256"
            if pin.exists():
                if pin.read_text().strip() != policy_digest():
                    raise ValueError("Checkpoint belongs to a different policy or engine revision")
            elif any(checkpoints.glob("*.json")):
                raise ValueError("Use a new directory for checkpoints without a policy digest")
            else:
                pin.write_text(policy_digest() + "\n")
        rows_by_board = {}
        if checkpoints:
            for slot in slots:
                saved = checkpoints / (str(slot["board"]) + ".json")
                if saved.exists():
                    row = json.loads(saved.read_bytes())
                    assert (
                        row["layout"] == slot["layout"]
                        and row["stock_trace"] == slot["stock"]["trace"]
                    )
                    rows_by_board[slot["board"]] = row
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            futures = {
                pool.submit(collect, s): s["board"]
                for s in slots
                if s["board"] not in rows_by_board
            }
            errors = []
            for done in as_completed(futures):
                board = futures[done]
                exc = done.exception()
                if exc:
                    print("Board check failed", board, repr(exc), str(exc.__cause__), flush=True)
                    errors.append(board)
                    continue
                row = done.result()
                rows_by_board[board] = row
                if checkpoints:
                    (checkpoints / (str(board) + ".json")).write_bytes(ARENA["encode"](row))
                if len(rows_by_board) % 16 == 0:
                    print("Verified", len(rows_by_board), "card-study boards", flush=True)
            if errors:
                raise RuntimeError(f"Unresolved board checks: {errors}")
        rows = [rows_by_board[s["board"]] for s in slots]
        path.write_bytes(gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0))
    raw = gzip.decompress(path.read_bytes())
    rows = [json.loads(line) for line in raw.splitlines()]
    assert all(r["stock_trace"] == s["stock"]["trace"] for r, s in zip(rows, slots, strict=True))
    human = stac()
    summary = {
        "boards": len(rows),
        "eligible_boards": sum(r["menus"] > 0 for r in rows),
        "eligible_turns": sum(r["turns"] for r in rows),
        "eligible_menus": sum(r["menus"] for r in rows),
        "guarded_menus": sum(r["guarded"] for r in rows),
        "proven_boards": sum(bool(r["root"]) for r in rows),
        "earlier_wins": sum(
            bool(r["root"]) and r["winner"] == r["stock_winner"] and r["turn"] < r["stock_turn"]
            for r in rows
        ),
        "stock_wins": sum(r["stock_winner"] == r["seat"] for r in rows),
        "wins": sum(r["winner"] == r["seat"] for r in rows),
        "journal_sha256": ARENA["sha"](raw),
        "stac": human,
    }
    if args.mode == "run":
        ARENA["dump"](HERE / "results.json", summary)
    else:
        assert json.loads((HERE / "results.json").read_bytes()) == summary
        if args.mode == "replay":
            _configure_worker()
            for r, s in zip(rows, slots, strict=True):
                if r["root"]:
                    assert ARENA["encode"](collect(s)) == ARENA["encode"](r)
    print({k: v for k, v in summary.items() if k != "stac"}, "human_menus", len(human))


if __name__ == "__main__":
    main()
