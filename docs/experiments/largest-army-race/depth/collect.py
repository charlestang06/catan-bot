"""Recreate two frozen purchase positions and extend their original chance schedules."""

import argparse
import importlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRESH = HERE.parent / "positions"
sys.path.insert(0, str(FRESH))
forks = importlib.import_module("forks")
panel = forks.panel
DOMAIN = 998614
FIRST, STOP = 8, 32


def assignments():
    src = json.loads((FRESH / "candidate-lock.json").read_bytes())
    assert src == forks.sources()
    rows, seed_sha = panel.read_rows(FRESH / "screen.jsonl.gz")
    quotes, quote_sha = panel.read_rows(FRESH / "quotes.jsonl.gz")
    selection = json.loads((FRESH / "selection.json").read_bytes())
    assert selection == {
        "screen_sha256": seed_sha,
        "quotes_sha256": quote_sha,
        **forks.select(quotes),
    }
    selected = sorted(q["board"] for q in quotes if q["candidate"] != q["released"])
    assert len(selected) == 2 and set(selected).issubset(selection["selected"])
    assert len(rows) == 128 and len(quotes) == 54 and forks.screen.DOMAIN == DOMAIN
    lookup = {q["board"]: q for q in quotes}
    paths = [
        "candidate-lock.json",
        "positions/candidate-lock.json",
        "positions/freeze.json",
        "positions/selection.json",
        "positions/screen.jsonl.gz",
        "positions/quotes.jsonl.gz",
        "depth/PROTOCOL.md",
        "depth/collect.py",
    ]
    sources = {name: panel.sha((HERE.parent / name).read_bytes()) for name in paths}
    slots = json.loads((FRESH / "freeze.json").read_bytes())["schedule"]
    tasks = [
        (s, r, lookup[r["board"]])
        for s, r in zip(slots, rows, strict=True)
        if r["board"] in selected
    ]
    verify = []
    for s, _, q in tasks:
        assert s["board"] == q["board"] and s["seat"] == q["seat"]
        verify.append(
            {
                "board": q["board"],
                "seat": q["seat"],
                "target": q["target"],
                "candidate": q["candidate"],
                "released": q["released"],
                "seeds": [
                    forks.parent.arena["_key"](DOMAIN, q["board"], q["seat"], i, 1)
                    for i in range(FIRST, STOP)
                ],
            }
        )
    return {
        "files": sources,
        "candidate_sha256": panel.sha(forks.CANDIDATE.read_bytes()),
        "domain": DOMAIN,
        "index_start": FIRST,
        "exclusive_stop": STOP,
        "assignments": verify,
    }, tasks


def generate(task):
    slot, original, q, indices = task
    row, saved = forks.screen.capture(slot)
    assert panel.encode(row) == panel.encode(original) and panel.encode(
        forks.make_quote(row)
    ) == panel.encode(q)
    driver, actor = saved["state"]
    pairs = []
    for i in indices:
        seed = forks.parent.arena["_key"](DOMAIN, slot["board"], slot["seat"], i, 1)
        pair = {"seed": seed}
        for name, kind in zip(panel.ARMS, (forks.parent.SETTLE, forks.parent.CARD), strict=True):
            pair[name] = forks.play(driver, actor, seed, saved[kind], row["target"])
        a, b = pair["settlement"], pair["card"]
        assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
        assert a["site"]["vertex"] == q["target"] and a["site"]["turn"] == q["turn"]
        pairs.append(pair)
    return {"board": q["board"], "futures": pairs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "play", "verify"))
    args = parser.parse_args()
    bindings, tasks = assignments()
    receipt = HERE / "freeze.json"
    if args.phase == "lock":
        with receipt.open("x") as f:
            print(json.dumps(bindings, indent=2), file=f)
        return
    assert bindings == json.loads(receipt.read_bytes())
    store = HERE / "extra.jsonl.gz"
    if args.phase == "play":
        rows = panel.run_pool(generate, [(*t, range(FIRST, STOP)) for t in tasks], 2)
        panel.write_rows(store, rows)
    rows, sha = panel.read_rows(store)
    for row, a in zip(rows, bindings["assignments"], strict=True):
        assert [p["seed"] for p in row["futures"]] == a["seeds"] and row["board"] == a["board"]
    if args.phase == "verify":
        for task, row in zip(tasks, rows, strict=True):
            # Regenerate the first additional pair from each distinct position.
            repeat = generate((*task, [FIRST]))
            assert panel.encode(repeat["futures"][0]) == panel.encode(row["futures"][0])
    print(
        len(rows),
        "positions,",
        sum(len(r["futures"]) for r in rows),
        "paired futures,",
        sha,
        flush=True,
    )


if __name__ == "__main__":
    main()
