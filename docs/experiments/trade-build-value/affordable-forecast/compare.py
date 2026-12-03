"""Pair the affordability-conditioned arm with the frozen trial's identical assignments."""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from itertools import zip_longest
from pathlib import Path

import numpy as np


HERE = Path(__file__).resolve().parent


def rows(path):
    with gzip.open(path, "rt") as stream:
        for line in stream:
            yield json.loads(line)


def terms(o):
    return [o["recipient"], o["give"], o["receive"]]


def first_change(row, full):
    masked = row["arm"]
    for a,b in zip_longest(masked["offers"], full["offers"]):
        assert a is not None and b is not None, "one policy abstained before any ranking difference"
        assert (a["trace_before"], a["turn"]) == (b["trace_before"], b["turn"])
        if terms(a) != terms(b):
            assert a["extra"] and b["extra"]
            desc = row["deviations_vs_original"][str(a["turn"])]
            assert desc["choices"]["original"]["terms"] == terms(b)
            assert desc["choices"]["conditioned"]["terms"] == terms(a)
            return dict(board=row["board"], seat=row["seat"], turn=a["turn"], decision=desc,
                        conditioned=a, original=b, conditioned_win=masked["won"], original_win=full["won"])
        assert a["accepted"] == b["accepted"]
    assert masked["trace"] == full["trace"] and masked["winner"] == full["winner"]


def compare(panel):
    records = {(r["board"],r["seat"]):r for r in rows(HERE / f"{panel}.jsonl.gz")}
    refs = ("full", "learned", "v5", "terms", "prior")
    games = defaultdict(list)
    changes = []
    latency, wins, accepted, offers = [], Counter(), 0, 0
    for original in rows(HERE.parent / "gameplay" / panel / "cases.jsonl.gz"):
        key = original["board"], original["seat"]
        if key not in records:
            continue
        row = records.pop(key)
        for field in ("layout", "clockwise", "chance", "setup"):
            assert row[field] == original[field], (key, field)
        arm = row["arm"]
        assert arm["winner"] in (0,1,2,3) and arm["won"] == (arm["winner"] == key[1])
        wins["conditioned"] += int(arm["won"])
        for name in refs:
            wins[name] += int(original["arms"][name]["won"])
        games[key[0]].append((key[1], {name:int(arm["won"])-int(original["arms"][name]["won"])
                                        for name in refs}))
        changed = first_change(row, original["arms"]["full"])
        if changed is not None:
            changes.append(changed)
        latency.extend(arm["latencies"])
        offers += len(arm["offers"])
        accepted += sum(o["accepted"] for o in arm["offers"])
    assert not records and len(games) == (1 if panel == "smoke" else 64)
    assert all(sorted(s for s,_ in group) == [0,1,2,3] for group in games.values())
    boards = sorted(games)
    draws = np.random.default_rng(198969019).integers(len(boards),size=(20000,len(boards)))
    pairs = {}
    for name in refs:
        blocks = np.array([sum(d[name] for _,d in games[b])/4 for b in boards])
        discord = Counter(d[name] for group in games.values() for _,d in group)
        pairs[name] = dict(conditioned_only=discord[1], reference_only=discord[-1],
                           win_difference=float(blocks.mean()), board_ci95=np.quantile(blocks[draws].mean(axis=1),[.025,.975]).tolist())
    assert all(changes[i]["board"] <= changes[i+1]["board"] for i in range(len(changes)-1))
    summary = dict(boards=len(boards), assignments=4*len(boards), wins=dict(wins),
                   conditioned_minus=pairs, first_differing_games=len(changes),
                   first_change_acceptance=dict(conditioned=sum(c["conditioned"]["accepted"] for c in changes),
                                                original=sum(c["original"]["accepted"] for c in changes)),
                   example=changes[0] if changes else None, offers=offers, accepted=accepted, windows=len(latency),
                   proposal_latency_ms_p50_p95=np.quantile(latency,[.5,.95]).tolist())
    (HERE / f"{panel}-comparison.json").write_text(json.dumps(summary,indent=2) + "\n")
    print(panel, len(boards), dict(wins), pairs["full"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel",choices=("smoke","confirmation"))
    compare(parser.parse_args().panel)
