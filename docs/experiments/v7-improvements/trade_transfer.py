"""Run the preregistered v8 trade comparison, including the delayed first offer."""

import gzip
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from verify_trade_dispatch import play

from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
DOMAIN = 964721
BOARDS = range(964721000, 964721064)
FIELDS = ("ordinary", "premium", "peer", "mixed")
TIMINGS = ("single", "after-abstention", "second-window", "defer-until-offer")


def run_board(board):
    offset = board - BOARDS.start
    seat, field = offset // 4 % 4, FIELDS[offset % 4]
    games = {mode: play(board, seat, field, mode, domain=DOMAIN, v8=True) for mode in TIMINGS}
    control = games["single"]
    for game in games.values():
        assert game["scores"][game["winner"]] >= 10 and game["deck"] == control["deck"]
        assert all(a == b for a, b in zip(game["rolls"], control["rolls"]))
    return {"board": board, "seat": seat, "field": field, "games": games}


def summarize(rows, mode, base):
    grouped = []
    for field in FIELDS:
        diffs = []
        for r in rows:
            if r["field"] != field:
                continue
            a, b = (r["games"][name]["winner"] == r["seat"] for name in (mode, base))
            diffs.append(int(a) - int(b))
        grouped.append(diffs)
    rng = np.random.default_rng(DOMAIN)
    means = [rng.choice(x, (20000, len(x))).mean(axis=1) for x in grouped]
    delta = np.array(grouped)
    return {
        "mode": mode,
        "base": base,
        "won_gained": int((delta == 1).sum()),
        "won_lost": int((delta == -1).sum()),
        "delta_pp": 100 * delta.mean(),
        "ci95_pp": np.quantile(np.mean(means, axis=0) * 100, [0.025, 0.975]).tolist(),
        "changed": sum(r["games"][mode]["trace"] != r["games"][base]["trace"] for r in rows),
    }


if __name__ == "__main__":
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(2, initializer=_configure_worker) as pool,
    ):
        rows = list(pool.map(run_board, BOARDS, chunksize=1))
    raw = b"".join(json.dumps(r, sort_keys=True).encode() + b"\n" for r in rows)
    (HERE / "trade-transfer-games.jsonl.gz").write_bytes(gzip.compress(raw, mtime=0))
    late = [
        offer for r in rows for offer in r["games"]["defer-until-offer"]["late_offers"].values()
    ]
    assert all(o["accepted"] is not None for o in late)
    results = {
        "games": len(rows) * len(TIMINGS),
        "journal_sha256": hashlib.sha256(raw).hexdigest(),
        "wins": {m: sum(r["games"][m]["winner"] == r["seat"] for r in rows) for m in TIMINGS},
        "contrasts": [summarize(rows, m, "single") for m in TIMINGS[1:]]
        + [summarize(rows, "defer-until-offer", "after-abstention")],
        "late_offers": len(late),
        "accepted": sum(o["accepted"] for o in late),
        "followed_by_point_build": sum(o["purchase"] is not None for o in late),
    }
    (HERE / "trade-transfer.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results))
