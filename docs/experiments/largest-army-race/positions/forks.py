"""Price frozen positions, sample before outcomes, and play both purchases to victory."""

import argparse
import hashlib
import importlib.util
import json
import sys
from collections import defaultdict
from dataclasses import asdict
from functools import lru_cache
from unittest.mock import patch

import screen

from colonist_rl.adapters.observation_io import view_from_dict

HERE = screen.HERE
panel, parent = screen.panel, screen.parent
MATCHED = panel.matched
CANDIDATE = HERE.parent / "candidate.py"
FUTURES = 8
GROUP_CAPS = (("disagree", 14), ("buy", 4), ("settle", 28))


@lru_cache(maxsize=1)
def candidate():
    name = "frozen_army_position_candidate"
    spec = importlib.util.spec_from_file_location(name, CANDIDATE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def sources():
    import inspect

    archived = json.loads((HERE / "freeze.json").read_bytes())
    assert archived["sources"] == screen.sources()
    paths = [
        HERE / "freeze.json",
        HERE / "forks.py",
        HERE / "score.py",
        CANDIDATE,
        panel.HERE / "study.py",
    ]
    # Keep the production dependency receipt alongside the candidate checksum.
    return {
        "files": {str(p.relative_to(screen.STUDIES)): panel.sha(p.read_bytes()) for p in paths},
        "runtime": MATCHED.identities()["game_sources"],
        "quote_function": candidate().price_army_race.__name__,
        "quote_source": panel.sha(inspect.getsource(candidate().price_army_race).encode()),
    }


def make_quote(row):
    if "price" not in row:
        return None
    v = view_from_dict(row["observation"])
    own = next(p for p in v.players if p.player_id == v.player_id)
    rivals = [p for p in v.players if p.player_id != v.player_id]
    race = candidate().price_army_race(v, row["target"], row["price"])
    assert race is not None
    winner_points = max(p.victory_points for p in rivals)
    return {
        "board": row["board"],
        "field": row["field"],
        "seat": row["seat"],
        "target": row["target"],
        "turn": v.context.turn_number,
        "points": v.own_victory_points,
        "played": own.played_knights,
        "held_knights": v.development[0],
        "root_holder": holder(v),
        "leaders": [p.player_id for p in rivals if p.victory_points == winner_points],
        "max_rival_points": winner_points,
        "released": row["price"]["buy_card"],
        "candidate": race.buy_card,
        "price": json.loads(panel.encode(asdict(race))),
    }


def cell(q):
    return [
        q["field"],
        "two_or_more" if q["played"] >= 2 else "under_two",
        "card" if q["candidate"] else "settle",
        "card" if q["released"] else "settle",
    ]


def select(quotes):
    cells = defaultdict(list)
    for q in quotes:
        cells[tuple(cell(q))].append(q["board"])
    for pool in cells.values():
        pool.sort(key=lambda b: hashlib.sha256(f"998614 position {b}".encode()).digest())
    members = defaultdict(list)
    for key in sorted(cells):
        group = "disagree" if key[2] != key[3] else ("buy" if key[2] == "card" else "settle")
        members[group].append(key)
    count = {key: 0 for key in cells}
    selected = []

    def take(group, n):
        start = len(selected)
        while len(selected) < 28 and len(selected) - start < n:
            available = [k for k in members[group] if count[k] < len(cells[k])]
            if not available:
                break
            key = min(available, key=lambda k: (count[k], k))
            selected.append(cells[key][count[key]])
            count[key] += 1

    for group, cap in (*GROUP_CAPS, ("disagree", 28), ("buy", 28)):
        take(group, cap)
    assert all(count.values()) and len(set(selected)) == min(28, len(quotes))
    return {
        "selected": sorted(selected),
        "cells": [
            {"cell": list(key), "eligible": len(pool), "sampled": count[key]}
            for key, pool in sorted(cells.items())
        ],
    }


def holder(view):
    holders = [p.player_id for p in view.players if p.has_largest_army]
    assert len(holders) <= 1
    return holders[0] if holders else None


def play(driver, focal, seed, purchase, target):
    seat = driver.learner
    initial = holder(driver.view)
    events, transfers, cities = [], [], []
    face = None
    terminal_holder = None

    class ObservedTape(MATCHED.original_tape):
        def step(self, branch, view, move):
            nonlocal face, terminal_holder
            turn, actor = view.context.turn_number, view.player_id
            before = holder(view)
            first = view.context.version == driver.view.context.version
            if first and move.kind == parent.CARD:
                assert actor == seat and move == purchase
                before_draw = tuple(branch.env.game.state.development_listdeck)
            step = super().step(branch, view, move)
            after = holder(step.observation)
            if first and move.kind == parent.CARD:
                assert tuple(branch.env.game.state.development_listdeck) == before_draw[:-1]
                face = before_draw[-1]
            if before != after:
                assert move.kind == "PLAY_KNIGHT_CARD" and after == actor
                transfers.append({"turn": turn, "from": before, "to": after})
            if actor == seat and move.kind == "BUILD_CITY":
                cities.append([turn, move.target])
            if before != after or (
                actor == seat and move.kind in (parent.SETTLE, "BUILD_CITY", "PLAY_KNIGHT_CARD")
            ):
                events.append([turn, actor, move.kind, move.target, after])
            if step.terminated:
                terminal_holder = after
            return step

    with patch.dict(parent.arena, {"ChanceTape": ObservedTape}):
        record = MATCHED.original_continuation(driver, focal, seed, purchase, target)
    assert record["points"][record["winner"]] >= 10
    assert (face is not None) == (purchase.kind == parent.CARD)
    assert terminal_holder == (transfers[-1]["to"] if transfers else initial)
    return {
        **record,
        "first_card": face,
        "army_transfers": transfers,
        "terminal_holder": terminal_holder,
        "cities": cities,
        "events": events,
    }


def fork(task):
    slot, original = task
    row, saved = screen.capture(slot)
    assert panel.encode(row) == panel.encode(original)
    driver, focal = saved["state"]
    pairs = []
    for i in range(FUTURES):
        seed = parent.arena["_key"](screen.DOMAIN, slot["board"], slot["seat"], i, 1)
        pair = {"seed": seed}
        for arm, kind in zip(panel.ARMS, (parent.SETTLE, parent.CARD), strict=True):
            pair[arm] = play(driver, focal, seed, saved[kind], row["target"])
        a, b = pair["settlement"], pair["card"]
        assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
        assert (
            a["site"]["status"] == "exact_focal"
            and a["site"]["turn"] == driver.view.context.turn_number
        )
        pairs.append(pair)
    return {"board": slot["board"], "futures": pairs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "select", "run", "verify"))
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    source_lock = HERE / "candidate-lock.json"
    if args.phase == "lock":
        with source_lock.open("x") as stream:
            stream.write(json.dumps(sources(), indent=2) + "\n")
        return
    assert json.loads(source_lock.read_bytes()) == sources()
    rows, screen_sha = panel.read_rows(HERE / "screen.jsonl.gz")
    slots = json.loads((HERE / "freeze.json").read_bytes())["schedule"]
    lookup = {r["board"]: (s, r) for r, s in zip(rows, slots, strict=True)}
    assert len(lookup) == screen.COUNT
    receipt = HERE / "selection.json"
    quote_path = HERE / "quotes.jsonl.gz"
    if args.phase == "select":
        eligible = [r for r in rows if "price" in r]
        quotes = panel.run_pool(make_quote, eligible, args.workers)
        q_sha = panel.write_rows(quote_path, quotes)
        panel.dump(receipt, {"screen_sha256": screen_sha, "quotes_sha256": q_sha, **select(quotes)})
    quotes, q_sha = panel.read_rows(quote_path)
    sample = json.loads(receipt.read_bytes())
    assert sample == {"screen_sha256": screen_sha, "quotes_sha256": q_sha, **select(quotes)}
    tasks = [lookup[board] for board in sample["selected"]]
    journal = HERE / "pairs.jsonl.gz"
    if args.phase == "select":
        return print(len(quotes), "eligible positions,", len(tasks), "selected", flush=True)
    if args.phase == "run":
        print("Playing", len(tasks) * FUTURES * 2, "complete continuations", flush=True)
        panel.write_rows(journal, panel.run_pool(fork, tasks, args.workers))
    pairs, digest = panel.read_rows(journal)
    assert [r["board"] for r in pairs] == sample["selected"]
    if args.phase == "verify":
        panel._configure_worker()
        # The first representative of each available buy/settle disagreement direction
        # and one agreement are fully regenerated with the original hidden game state.
        by_board = {q["board"]: q for q in quotes}
        seen = set()
        for record, task in zip(pairs, tasks, strict=True):
            q = by_board[record["board"]]
            direction = int(q["candidate"]) - int(q["released"])
            if direction in seen:
                continue
            assert panel.encode(make_quote(task[1])) == panel.encode(q)
            assert panel.encode(fork(task)) == panel.encode(record)
            seen.add(direction)
        print("Verified complete replays for", len(seen), "distinct policy comparisons")
    print(len(pairs), "paired positions", digest, flush=True)


if __name__ == "__main__":
    main()
