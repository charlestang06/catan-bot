"""Replay four new dice/steal tapes at the first naturally changed menu of each type."""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

from study import ARENA, ARMS, HERE, Monitor, compact, game, read_rows, reply, signature

from tools.fast_paired_study import _configure_worker, _single_thread_environment


def jobs(rows):
    found = {}
    for row in rows:
        available = [(a, row["arms"][a]["root"]) for a in ARMS if row["arms"][a]["root"]]
        for kind in ("robber", "incoming", "outgoing"):
            eligible = [(a, q) for a, q in available if q["origin"] == kind]
            if not eligible or kind in found:
                continue
            version = min(q["version"] for a, q in eligible)
            eligible = [(a, q) for a, q in eligible if q["version"] == version]
            slot = {k: row[k] for k in ("board", "chance", "field", "layout", "seat")}
            found[kind] = [(slot, eligible, repeat) for repeat in range(4)]
    return [item for group in found.values() for item in group]


def replay(job):
    slot, roots, repeat = job
    first = roots[0][1]
    version = first["version"]
    key = ARENA["_key"](slot["chance"], 811273, repeat)
    run = ARENA["run_game"]
    original = run.__globals__["ChanceTape"]

    class SuffixTape(original):
        def step(self, driver, view, action):
            if view.context.version >= version:
                self.seed = key
            return super().step(driver, view, action)

    with patch.dict(run.__globals__, {"ChanceTape": SuffixTape}):
        stock, events = game(slot, Monitor(()))
        alternatives = {}
        seen_choices = {}
        for arm, root in roots:
            # JSON stores the five-resource vectors as lists. Rebuild the tuples that
            # the live TradeOffer exposes before requiring exact offer identity.
            for label in ("stock", "selected"):
                item = root[label]["decision"]
                if item and "give" in item:
                    root[label]["decision"] = {
                        **item,
                        "give": tuple(item["give"]),
                        "receive": tuple(item["receive"]),
                    }
            move = ARENA["encode"](root["selected"]["decision"])
            if move not in seen_choices:
                forced = Monitor((), replay=root)
                seen_choices[move] = game(slot, forced)
                assert forced.visited
            raw, changed = seen_choices[move]
            assert raw["deck"] == stock["deck"]
            assert all(a == b for a, b in zip(raw["rolls"], stock["rolls"]))
            a, b = next((a, b) for a, b in zip(events, changed) if a != b)
            assert a[:2] == b[:2] == [version, root["turn"]]
            before = [e for e in events if e[0] < version]
            assert before == [e for e in changed if e[0] < version]
            alternatives[arm] = {
                **compact(raw),
                "decision": root["selected"]["decision"],
                "responses": [reply(events, root), reply(changed, root)],
            }
    return {
        **slot,
        "repeat": repeat,
        "suffix_seed": key,
        "prefix_sha256": ARENA["sha"](ARENA["encode"](before)),
        "version": version,
        "origin": first["origin"],
        "deadline": first["turn"] + ((slot["seat"] - first["turn_owner"]) % 4 or 4),
        "stock": compact(stock),
        "arms": alternatives,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    assert json.loads((HERE / "freeze.json").read_bytes())["identity"] == signature()
    inputs = jobs(read_rows(HERE / "screen-games.jsonl.gz"))
    path = HERE / "fresh-suffixes.json"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            data = []
            for seq, r in enumerate(pool.map(replay, inputs), 1):
                data.append(r)
                print("verified alternative future", seq, "of", len(inputs), flush=True)
    else:
        data = json.loads(path.read_bytes())["cases"]
    summary = {}
    for (s, roots, repeat), row in zip(inputs, data, strict=True):
        assert s["board"] == row["board"] and row["repeat"] == repeat
        assert set(row["arms"]) == {a for a, _ in roots}
        for arm, a in row["arms"].items():
            counts = summary.setdefault(arm, Counter())
            b = row["stock"]
            pair = [q["winner"] == s["seat"] for q in (b, a)]
            counts.update(
                {
                    "pairs": 1,
                    "stock_wins": pair[0],
                    "wins": pair[1],
                    "gained": pair == [False, True],
                    "lost": pair == [True, False],
                }
            )
            late = [q["winner"] != s["seat"] and q["turn"] < row["deadline"] for q in (b, a)]
            counts["bought_turn"] += late == [True, False]
            counts["surrendered_turn"] += late == [False, True]
    result = {
        "distinct_roots": len({(r["board"], r["version"]) for r in data}),
        "summary": summary,
        "cases": data,
    }
    if args.mode == "run":
        ARENA["dump"](path, result)
    else:
        assert json.loads(path.read_bytes()) == result
        if args.mode == "replay" and inputs:
            _configure_worker()
            assert ARENA["encode"](replay(inputs[0])) == ARENA["encode"](data[0])
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
