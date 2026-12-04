"""Keep the complete stock follow-up after each forced purchase on a frozen menu."""

import argparse
import hashlib
import importlib.util
import json
import sys
from collections import defaultdict
from dataclasses import asdict
from functools import cache
from unittest.mock import patch

import panel

from colonist_rl.adapters.observation_io import view_from_dict

HERE, OLD, ENGINE = panel.HERE, panel.prior, panel.forks
CANDIDATE = HERE.parent / "candidate.py"
PURCHASES = {"BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"}


@cache
def model():
    name = "tested_public_continuation_candidate"
    spec = importlib.util.spec_from_file_location(name, CANDIDATE)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def identity():
    assert panel.sources() == json.loads((HERE / "freeze.json").read_bytes())["sources"]
    locked = json.loads((panel.PREVIOUS / "candidate-lock.json").read_bytes())
    assert locked == OLD.sources()
    receipt = HERE.parent / "candidate-lock.json"
    paths = (
        CANDIDATE,
        receipt,
        HERE / "freeze.json",
        HERE / "branches.py",
        HERE / "estimate.py",
        panel.PREVIOUS / "candidate-lock.json",
        panel.PREVIOUS / "forks.py",
        panel.PREVIOUS / "score.py",
    )
    return {str(p.relative_to(panel.STUDIES)): ENGINE.sha(p.read_bytes()) for p in paths}


def quote(row):
    old = OLD.make_quote(row)
    q = {k: v for k, v in old.items() if k not in ("price", "candidate")}
    view = view_from_dict(row["observation"])
    own = next(p for p in view.players if p.player_id == q["seat"])
    rivals = [p for p in view.players if p.player_id != q["seat"]]
    prediction = model().price_continuation(
        view, q["target"], base_price=row["price"], army_price=old["price"]
    )
    new = json.loads(ENGINE.encode(asdict(prediction)))
    q.update(
        source_quote=row["price"],
        army_price=old["price"],
        rollout_price=new,
        army=old["candidate"],
        candidate=prediction.buy_card,
        stock=False,
        player_points={str(p.player_id): p.victory_points for p in view.players},
        player_knights={str(p.player_id): p.played_knights for p in view.players},
    )
    needed = max(3, max(p.played_knights for p in rivals) + 1)
    q["race"] = bool(
        old["price"]["evaluated"]
        or new["evaluated"]
        or own.played_knights >= 2
        or own.has_largest_army
        or own.played_knights + view.development[0] + 1 >= needed
    )
    return q


def cell(q):
    choices = (q["released"], q["army"], q["candidate"])
    group = "disagree" if len(set(choices)) > 1 else "race" if q["race"] else "controls"
    return group, q["field"]


def choose(quotes):
    groups = defaultdict(list)
    for q in quotes:
        groups[cell(q)].append(q["board"])

    def order(board):
        return hashlib.sha256(f"998733 purchase position {board}".encode()).digest()

    for roots in groups.values():
        roots.sort(key=order)
    selected = {key: 1 for key in groups}
    assert len(selected) <= 24
    for priority, limit in (
        ("disagree", 12),
        ("race", 16),
        ("controls", 24),
        ("disagree", 24),
        ("race", 24),
    ):
        for _ in range(limit):
            cells = [k for k in groups if k[0] == priority and selected[k] < len(groups[k])]
            if not cells or sum(selected.values()) >= 24:
                break
            k = min(cells, key=lambda k: (selected[k], k))
            selected[k] += 1
    rows = [
        {"board": board, "depth": 8 if k[0] == "controls" else 12}
        for k, roots in groups.items()
        for board in roots[: selected[k]]
    ]
    return {
        "selected": sorted(rows, key=lambda r: r["board"]),
        "cells": [
            {"key": list(k), "eligible": len(roots), "sampled": selected[k]}
            for k, roots in sorted(groups.items())
        ],
    }


def actual(driver, seat_policy, seed, purchase, target):
    paid = []

    class LogPurchases(OLD.MATCHED.original_tape):
        def step(self, branch, view, move):
            if move.kind in PURCHASES:
                paid.append([view.context.turn_number, view.player_id, move.kind, move.target])
            return super().step(branch, view, move)

    with patch.object(OLD.MATCHED, "original_tape", LogPurchases):
        result = OLD.play(driver, seat_policy, seed, purchase, target)
    assert paid and paid[0][1:] == [driver.learner, purchase.kind, purchase.target]
    result["purchases"] = paid
    return result


def play(task):
    slot, source, n = task
    row, captured = panel.capture(slot)
    assert ENGINE.encode(row) == ENGINE.encode(source)
    driver, policy = captured["state"]
    pairs = []
    for i in range(n):
        seed = panel.parent.arena["_key"](panel.DOMAIN, slot["board"], slot["seat"], i, 1)
        pair = {"seed": seed}
        for arm, kind in zip(ENGINE.ARMS, (panel.parent.SETTLE, panel.parent.CARD), strict=True):
            pair[arm] = actual(driver, policy, seed, captured[kind], row["target"])
        a, b = pair["settlement"], pair["card"]
        assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
        assert (
            a["site"]["turn"] == driver.view.context.turn_number
            and a["site"]["vertex"] == row["target"]
        )
        pairs.append(pair)
    return {"board": slot["board"], "futures": pairs}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("lock", "select", "play", "replay"))
    cli.add_argument("--workers", type=int, default=3)
    args = cli.parse_args()
    receipt = HERE / "candidate-lock.json"
    if args.phase == "lock":
        assert not receipt.exists()
        return ENGINE.dump(receipt, identity())
    assert json.loads(receipt.read_bytes()) == identity()
    rows, screen_sha = ENGINE.read_rows(HERE / "screen.jsonl.gz")
    slots = json.loads((HERE / "freeze.json").read_bytes())["schedule"]
    assert len(rows) == 128
    root = {r["board"]: (s, r) for s, r in zip(slots, rows, strict=True)}
    receipt = HERE / "selection.json"
    journal = HERE / "quotes.jsonl.gz"
    if args.phase == "select":
        quotes = ENGINE.run_pool(quote, [r for r in rows if "price" in r], args.workers)
        quote_sha = ENGINE.write_rows(journal, quotes)
        ENGINE.dump(
            receipt, {"screen_sha256": screen_sha, "quotes_sha256": quote_sha, **choose(quotes)}
        )
    quotes, quote_sha = ENGINE.read_rows(journal)
    sample = json.loads(receipt.read_bytes())
    assert sample == {"screen_sha256": screen_sha, "quotes_sha256": quote_sha, **choose(quotes)}
    tasks = [(*root[r["board"]], r["depth"]) for r in sample["selected"]]
    if args.phase == "select":
        return print(
            "Selected", len(tasks), "roots; full games:", sum(t[-1] * 2 for t in tasks), flush=True
        )
    dest = HERE / "pairs.jsonl.gz"
    if args.phase == "play":
        print("Playing", len(tasks), "paired positions", flush=True)
        ENGINE.write_rows(dest, ENGINE.run_pool(play, tasks, args.workers))
    results, digest = ENGINE.read_rows(dest)
    assert len(tasks) == len(results)
    for r, task in zip(results, tasks, strict=True):
        assert r["board"] == task[0]["board"] and len(r["futures"]) == task[-1]
    if args.phase == "replay":
        lookup = {q["board"]: q for q in quotes}
        checked = set()
        for result, task in zip(results, tasks, strict=True):
            q = lookup[result["board"]]
            key = q["candidate"] - q["army"], q["rollout_price"]["evaluated"]
            if key in checked:
                continue
            checked.add(key)
            replay = play((*task[:2], 1))
            assert ENGINE.encode(replay["futures"][0]) == ENGINE.encode(result["futures"][0])
        print("Deterministic paired replays verified:", len(checked), flush=True)
    print("Verified", len(results), "positions", digest, flush=True)


if __name__ == "__main__":
    main()
