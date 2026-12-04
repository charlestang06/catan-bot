"""Separate 32-board test of an affordable development-card draw."""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from random import Random
from unittest.mock import patch

import numpy as np
import study
from draw_model import forecast, purchase, undealt
from model import N
from model import forecast as primary
from study import ARENA, HERE, PANEL, PRIOR, Monitor, game, paired, read_rows, signature, summarize

from tools.fast_paired_study import _configure_worker, _single_thread_environment


def identity():
    prior = json.loads((HERE / "freeze.json").read_bytes())
    assert signature() == prior["identity"]
    return {
        p: ARENA["sha"]((HERE / p).read_bytes())
        for p in ("freeze.json", "DRAW.md", "draw_model.py", "draw_study.py")
    }


def follow(slot):
    with patch.object(study, "forecast", forecast):
        return paired((slot, ("cards",), None))


def anchor():
    r = next(
        row
        for row in read_rows(PRIOR / "endgame/screen-games.jsonl.gz")
        if row["board"] == 811210084
    )
    prior_record = next(
        row
        for row in json.loads((HERE / "known-cases.json").read_bytes())
        if row["board"] == r["board"]
    )
    old_root = r["arms"]["robber"]["root"]
    root = prior_record["arms"]["cards"]["root"]
    slot = {k: r[k] for k in ("board", "seat", "layout", "field", "chance")}
    calls = []

    def compare(view, stock, choices, kind):
        base = primary(view, stock, choices, kind)["cards"]
        clone = forecast(view, stock, choices, kind, allow_buy=False)["cards"]
        for a, b in zip(base, clone, strict=True):
            assert a == {k: b[k] for k in a}
        extended = forecast(view, stock, choices, kind)["cards"]
        selection = study.select(extended, choices.index(stock), view.player_id, kind)
        comparison = {}
        for tag, decision in (
            ("stock", root["stock"]["decision"]),
            ("former_prior", old_root["selected"]["decision"]),
            ("primary", root["selected"]["decision"]),
            ("followup", extended[selection]["decision"]),
        ):
            i = next(i for i, z in enumerate(base) if z["decision"] == decision)
            comparison[tag] = {"primary": base[i], "draw": extended[i]}
        calls.append(comparison)
        return {"cards": extended}

    monitor = Monitor(("cards",), probe=(root["version"], root["origin"]))
    with patch.object(study, "forecast", compare):
        raw, _ = game(slot, monitor)
    assert raw["trace"] == r["stock"]["trace"] and len(calls) == 1
    with patch.object(study, "forecast", forecast):
        single = paired((slot, ("cards",), (root["version"], root["origin"])))
    return {
        "board": slot["board"],
        "seat": slot["seat"],
        "root_version": root["version"],
        "stock": single["stock"],
        "treatment": single["arms"]["cards"],
        "comparisons": calls[0],
    }


def smoke():
    bank = np.array([10, 10, 10, 10, 10])
    rates = np.array([4, 4, 4, 4, 4])
    h = np.zeros((4, 5), dtype=int)
    h[1] = [4, 0, 1, 1, 0]
    empty = np.zeros(5, dtype=int)
    paid, face, award, used_port = purchase(h, 1, rates, bank, empty, 0, 1, False, False)
    assert not paid.any() and face is None and award is None and used_port and h[1].sum() == 6
    h[1] = [0, 0, 1, 0, 0]
    old = empty.copy()
    old[1] = 1
    assert purchase(h, 1, rates, bank, empty, 0, 1, False, False) is None
    after, played, _, _ = purchase(h, 1, rates, bank, old, 0, 1, False, False)
    assert played == 1 and not after.any()
    # Only one victory point is undealt in each world, even though two were printed.
    from colonist_rl.board import BoardSpec, RulesConfig
    from colonist_rl.contracts import DecisionContext, Observation, PublicPlayer

    v = Observation(
        0,
        BoardSpec.from_hexes(((0, 0),)),
        RulesConfig(development_cards=(0, 0, 0, 0, 2)),
        DecisionContext("PLAY_TURN", 0, 0, 1),
        tuple(PublicPlayer(i, 2, 0, int(i == 1)) for i in range(4)),
        (0,) * 5,
        (0,) * 5,
        (),
        (),
        0,
        (),
    )
    held = np.zeros((N, 4, 5), dtype=int)
    held[:, 1, 4] = 1
    rest = undealt(v, held, Random(12))
    assert np.all(rest[:, 0] == 4) and np.all(rest[:, 1:] == -1)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("freeze", "run", "check", "probe", "replay"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    smoke()
    freeze = HERE / "draw-freeze.json"
    if args.mode == "freeze":
        assert not freeze.exists()
        slots = PANEL["schedule"](811272, 32)
        old = json.loads((HERE / "freeze.json").read_bytes())
        assert not {s["layout"] for s in slots}.intersection(
            s["layout"] for group in old["stages"].values() for s in group
        )
        ARENA["dump"](freeze, {"sources": identity(), "slots": slots})
        return
    locked = json.loads(freeze.read_bytes())
    assert locked["sources"] == identity()
    if args.mode == "probe":
        ARENA["dump"](HERE / "draw-anchor.json", anchor())
        return
    slots = locked["slots"]
    path = HERE / "draw-games.jsonl.gz"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for i, r in enumerate(pool.map(follow, slots), 1):
                rows.append(r)
                if i % 8 == 0:
                    print("verified", i, "of", len(slots), flush=True)
        study.dump_rows(path, rows)
    rows = read_rows(path)
    assert all(all(r[k] == s[k] for k in s) for r, s in zip(rows, slots, strict=True))
    summary = summarize(rows, ("cards",))["cards"]
    out = {"groups": summary, "journal_sha256": ARENA["sha"](gzip.decompress(path.read_bytes()))}
    target = HERE / "draw-summary.json"
    if args.mode == "run":
        ARENA["dump"](target, out)
    else:
        assert json.loads(target.read_bytes()) == out
        if args.mode == "replay":
            assert ARENA["encode"](anchor()) == ARENA["encode"](
                json.loads((HERE / "draw-anchor.json").read_bytes())
            )
            index = next((i for i, b in enumerate(rows) if b["arms"]["cards"]["root"]), 0)
            assert ARENA["encode"](follow(slots[index])) == ARENA["encode"](rows[index])
    print(summary, flush=True)


if __name__ == "__main__":
    main()
