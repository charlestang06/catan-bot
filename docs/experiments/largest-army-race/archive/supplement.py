"""Play new matched futures where the frozen Army race rule changes an older price."""

import argparse
import hashlib
import importlib
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
FRESH = HERE.parent / "positions"
sys.path.insert(0, str(FRESH))
forks = importlib.import_module("forks")
score = importlib.import_module("score")
panel = forks.panel
DOMAIN, DEPTH, MAX_POSITIONS = 998618, 16, 8


def bindings():
    lock = json.loads((FRESH / "candidate-lock.json").read_bytes())
    assert lock == forks.sources()
    return {
        str(p.relative_to(HERE.parents[1])): panel.sha(p.read_bytes())
        for p in (
            FRESH / "candidate-lock.json",
            HERE / "FORKS.md",
            Path(__file__),
            panel.HERE / "screen.jsonl.gz",
            panel.HERE / "freeze.json",
        )
    }


def pick():
    rows, digest = panel.read_rows(panel.HERE / "screen.jsonl.gz")
    assert digest == json.loads((panel.HERE / "summary.json").read_bytes())["screen_sha256"]
    quotes = [forks.make_quote(r) for r in rows if "price" in r]
    assert len(rows) == 384 and len(quotes) == 177
    disagreements = [q for q in quotes if q["candidate"] != q["released"]]

    def sample_key(q):
        return hashlib.sha256(f"{DOMAIN} {q['board']}".encode()).digest()

    selected = sorted(disagreements, key=sample_key)[:MAX_POSITIONS]
    return {
        "boards": len(rows),
        "eligible": len(quotes),
        "disagreements": len(disagreements),
        "candidate_buys": sum(q["candidate"] for q in quotes),
        "released_buys": sum(q["released"] for q in quotes),
        "selected": sorted(selected, key=lambda q: q["board"]),
    }


def collect(task):
    slot, original, q = task
    row, captured = panel.capture(slot)
    assert panel.encode(original) == panel.encode(row)
    assert panel.encode(forks.make_quote(row)) == panel.encode(q)
    driver, actor = captured["state"]
    futures = []
    for i in range(DEPTH):
        seed = panel.parent.arena["_key"](DOMAIN, slot["board"], slot["seat"], i, 1)
        pair = {"seed": seed}
        for arm, kind in zip(panel.ARMS, (panel.parent.SETTLE, panel.parent.CARD), strict=True):
            pair[arm] = forks.play(driver, actor, seed, captured[kind], row["target"])
        a, b = pair["settlement"], pair["card"]
        assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
        assert a["site"]["status"] == "exact_focal" and a["site"]["turn"] == q["turn"]
        futures.append(pair)
    return {"board": q["board"], "futures": futures}


def summarize(pairs, selection):
    result = []
    differences = []
    size = len(score.FIELDS)
    totals = np.zeros((2, size), dtype=int)
    labels = list(score.FIELDS)
    for q, r in zip(selection["selected"], pairs, strict=True):
        assert q["board"] == r["board"] and len(r["futures"]) == DEPTH
        arms = ("card", "settlement") if q["candidate"] else ("settlement", "card")
        vals = np.array([[score.measure(f[a], q)["flags"] for a in arms] for f in r["futures"]])
        assert vals.shape == (DEPTH, 2, size)
        sums = vals.sum(axis=0)
        diff = vals[:, 0, 0] - vals[:, 1, 0]
        differences.append(diff)
        totals += sums
        result.append(
            {
                "board": q["board"],
                "target": q["target"],
                "candidate_action": arms[0],
                "candidate_only_wins": int((diff > 0).sum()),
                "released_only_wins": int((diff < 0).sum()),
                "candidate": dict(zip(labels, sums[0].tolist(), strict=True)),
                "released": dict(zip(labels, sums[1].tolist(), strict=True)),
            }
        )
    out = {
        "positions": len(result),
        "pairs": len(result) * DEPTH,
        "boards": result,
        "candidate": dict(zip(labels, totals[0].tolist(), strict=True)),
        "released": dict(zip(labels, totals[1].tolist(), strict=True)),
    }
    if differences:
        rng = np.random.default_rng(DOMAIN)
        d = np.array(differences)
        out["win_difference_pp"] = float(100 * d.mean())
        across = 100 * d.mean(axis=1)[rng.integers(len(d), size=(20000, len(d)))].mean(axis=1)
        within = sum(rng.choice(x, size=(20000, DEPTH)).mean(axis=1) for x in d) * (100 / len(d))
        out["across_position_ci95_pp"] = np.quantile(across, [0.025, 0.975]).tolist()
        out["within_fixed_positions_ci95_pp"] = np.quantile(within, [0.025, 0.975]).tolist()
    return out


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("lock", "select", "play", "verify"))
    cli.add_argument("--workers", type=int, default=2)
    phase = cli.parse_args()
    lock = HERE / "disagreement-lock.json"
    if phase.phase == "lock":
        assert not lock.exists()
        panel.dump(lock, bindings())
        return
    assert bindings() == json.loads(lock.read_bytes())
    sel_path = HERE / "disagreements.json"
    if phase.phase == "select":
        panel.dump(sel_path, pick())
        return
    selection = json.loads(sel_path.read_bytes())
    rows, _ = panel.read_rows(panel.HERE / "screen.jsonl.gz")
    slots = json.loads((panel.HERE / "freeze.json").read_bytes())["schedule"]
    records = {r["board"]: (s, r) for s, r in zip(slots, rows, strict=True)}
    tasks = [(*records[q["board"]], q) for q in selection["selected"]]
    archive = HERE / "disagreement-pairs.jsonl.gz"
    if phase.phase == "play":
        panel.write_rows(archive, panel.run_pool(collect, tasks, phase.workers))
    paired, sha = panel.read_rows(archive)
    out = {"pairs_sha256": sha, "results": summarize(paired, selection)}
    stats = HERE / "disagreement-summary.json"
    if phase.phase == "play":
        panel.dump(stats, out)
    else:
        assert json.loads(stats.read_bytes()) == out and pick() == selection
        if tasks:
            assert panel.encode(collect(tasks[0])) == panel.encode(paired[0])
    print(
        out["results"]["positions"],
        "positions,",
        out["results"]["pairs"],
        "paired futures",
        flush=True,
    )


if __name__ == "__main__":
    main()
