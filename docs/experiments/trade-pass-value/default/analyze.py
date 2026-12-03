"""Compare matched complete native-v6 outcomes and their first changed proposal."""

import argparse
from collections import Counter, defaultdict
import gzip
import itertools
import json

import numpy as np
from freeze import HERE, encode, digest
from run import BOARDS, read, cache_path

ARMS = ("default", "learned", "pass")
PAIRS = (("learned", "default"), ("pass", "learned"), ("pass", "default"))


def first_change(a, b, left, right):
    assert a["setup"] == b["setup"]
    n = min(len(a["rolls"]), len(b["rolls"]))
    assert n and a["rolls"][:n] == b["rolls"][:n]
    for u, v in itertools.zip_longest(a["windows"], b["windows"]):
        assert u is not None and v is not None, "opportunity diverged without a changed send"
        assert (
            u["prefix"] == v["prefix"]
            and u["turn"] == v["turn"]
            and u["protected"] == v["protected"]
        )
        if u["sent"] != v["sent"]:
            assert u["protected"] is None
            if right == "learned":
                assert u["sent"] is None and u["fallback"] == v["sent"] == v["fallback"]
            else:
                assert u["sent"] is not None and u["sent"] == u["fallback"] and v["sent"] is None
            sent = v if right == "learned" else u
            return dict(
                turn=sent["turn"],
                prefix=sent["prefix"],
                sent=sent["sent"],
                hand=sent["hand"],
                own_points=sent["own_points"],
                recipient_points=sent["recipient_points"],
                accepted=sent["accepted"],
                first_paid=sent.get("first_paid"),
            )
        assert u.get("accepted") == v.get("accepted") and u.get("first_paid") == v.get("first_paid")
    assert a["winner"] == b["winner"] and a["trace"] == b["trace"]
    return None


def records(panels):
    for board, spec in sorted(BOARDS.items(), key=lambda pair: int(pair[0])):
        if spec["panel"] not in panels:
            continue
        for slot in spec["slots"]:
            arms = {}
            for name in ARMS:
                row = read(cache_path(int(board), slot["seat"], name))
                assert (row["board"], row["slot"], row["layout"], row["arm"]) == (
                    int(board),
                    slot,
                    spec["layout"],
                    name,
                )
                stamp = HERE / ("pass-lock.json" if name == "pass" else "control-lock.json")
                assert digest(stamp) == row["lock"]
                arms[name] = row["run"]
                assert arms[name]["winner"] in range(4) and arms[name]["won"] == (
                    arms[name]["winner"] == slot["seat"]
                )
            yield dict(
                board=int(board),
                seat=slot["seat"],
                clockwise=slot["clockwise"],
                chance=slot["chance"],
                layout=spec["layout"],
                arms=arms,
            )


def boots(blocks):
    if len(blocks) < 2:
        return None
    arr = np.asarray(blocks)
    rng = np.random.default_rng(199106897)
    means = []
    for _ in range(20):
        draws = rng.integers(len(arr), size=(1000, len(arr)))
        means.extend(arr[draws].mean(axis=1))
    return np.quantile(means, [0.025, 0.975]).tolist()


def effect(rows, left, right):
    joint = Counter()
    byboard = defaultdict(list)
    byseat = defaultdict(list)
    different = []
    for row in rows:
        a, b = row["arms"][left], row["arms"][right]
        i, j = int(a["won"]), int(b["won"])
        byboard[row["board"]].append(i - j)
        byseat[row["seat"]].append(i - j)
        joint[i, j] += 1
        c = first_change(a, b, left, right)
        if c is not None:
            different.append((row, c))
    summed = np.array([sum(block) / len(block) for _, block in sorted(byboard.items())])
    assert len(byseat) == 4 and all(len(block) == 4 for block in byboard.values())
    accepted = sum(c["accepted"] for _, c in different)
    change = dict(
        n=len(different),
        accepted_on_sending_arm=accepted,
        identical_terminal=len(rows) - len(different),
    )
    if different:
        firstrow, example = different[0]
        change["first"] = {
            **example,
            "board": firstrow["board"],
            "seat": firstrow["seat"],
            "winners": {k: firstrow["arms"][k]["winner"] for k in (left, right)},
        }
        if right == "learned":
            change["recipient_win_send_vs_pass"] = [
                sum(r["arms"][a]["winner"] == c["sent"][0] for r, c in different)
                for a in (right, left)
            ]
            change["focal_win_send_vs_pass"] = [
                sum(r["arms"][a]["won"] for r, c in different) for a in (right, left)
            ]
    return dict(
        first_wins=joint[1, 1] + joint[1, 0],
        second_wins=joint[1, 1] + joint[0, 1],
        discordant=[joint[1, 0], joint[0, 1]],
        both_won=joint[1, 1],
        neither=joint[0, 0],
        delta=float(summed.mean()),
        whole_board_ci95=boots(summed),
        changes=change,
        seat_delta=[float(np.mean(byseat[i])) for i in range(4)],
    )


def summarize(rows):
    out = {
        "boards": len({r["board"] for r in rows}),
        "assignments": len(rows),
        "arm_games": len(rows) * 3,
        "arms": {},
        "contrasts": {},
    }
    for arm in ARMS:
        windows = [w for row in rows for w in row["arms"][arm]["windows"]]
        proposals = [w for w in windows if w["sent"] is not None]
        fallback = [w for w in windows if w["fallback"] is not None]
        out["arms"][arm] = dict(
            wins=sum(row["arms"][arm]["won"] for row in rows),
            windows=len(windows),
            sent=len(proposals),
            accepted=sum(w["accepted"] for w in proposals),
            fallback_considered=len(fallback),
            fallback_withheld=sum(w["sent"] is None for w in fallback),
            latency_ms_p50_p95=np.quantile([w["ms"] for w in windows], [0.5, 0.95]).tolist(),
        )
    for left, right in PAIRS:
        name = left + "_minus_" + right
        out["contrasts"][name] = effect(rows, left, right)
        pool = {}
        for k, n in (("three_v6", 3), ("mixed", 1)):
            sub = [r for r in rows if r["clockwise"].count("v6") == n]
            if sub:
                e = effect(sub, left, right)
                pool[k] = {
                    i: e[i] for i in ("first_wins", "second_wins", "delta", "whole_board_ci95")
                }
        out["contrasts"][name]["pools"] = pool
    return out


def analyze(panel):
    dest = HERE / panel
    dest.mkdir(exist_ok=True)
    if panel == "combined":
        rows = []
        for p in ("confirmation", "replication"):
            with gzip.open(HERE / p / "cases.jsonl.gz", "rt") as stream:
                rows.extend(map(json.loads, stream))
    else:
        rows = list(records([panel]))
        (dest / "cases.jsonl.gz").write_bytes(
            gzip.compress(b"".join(encode(r) + b"\n" for r in rows), mtime=0)
        )
    assert len({(r["board"], r["seat"]) for r in rows}) == len(rows)
    out = summarize(rows)
    (dest / "summary.json").write_text(json.dumps(out, indent=2) + "\n")
    print(
        panel, out["boards"], "boards", {k: a["wins"] for k, a in out["arms"].items()}, flush=True
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "panel", choices=["smoke", "pilot", "confirmation", "replication", "combined"]
    )
    analyze(parser.parse_args().panel)
