"""Apply the frozen Army race rule to existing paired continuations from saved player views."""

import argparse
import gzip
import hashlib
import importlib.util
import json
import runpy
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner.waiting_cost import price_waiting_cost
from colonist_rl.race_action_effects import _key

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[1]
EARLIER = STUDIES / "waiting-cost-pricer/extended"
BASE = runpy.run_path(str(EARLIER / "archive/analyze.py"))
ENCODE = BASE["encode"]


def source_identity(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows_from(path):
    with gzip.open(path, "rt") as stream:
        return list(map(json.loads, stream))


def views():
    for cohort, name, domain, depth, count, expected_sha in BASE["JOURNALS"]:
        path = STUDIES / name
        assert source_identity(path) == expected_sha
        roots = [r for r in rows_from(path) if r.get("futures")]
        assert len(roots) == count
        for r in roots:
            assert len(r["futures"]) == depth
            yield cohort, domain, r, r["futures"]
    screen = rows_from(EARLIER / "positions/screen.jsonl.gz")
    sample = rows_from(EARLIER / "positions/pairs.jsonl.gz")
    frozen = json.loads((EARLIER / "positions/summary.json").read_bytes())
    for name in ("screen", "pairs"):
        raw = gzip.decompress((EARLIER / f"positions/{name}.jsonl.gz").read_bytes())
        assert hashlib.sha256(raw).hexdigest() == frozen[f"{name}_sha256"]
    by_board = {r["board"]: r for r in screen}
    assert len(by_board) == 384 and len(sample) == 31
    for r in sample:
        view = by_board[r["board"]]
        cohort = (
            "extension_priced_buys" if view["price"]["buy_card"] else "extension_sampled_settles"
        )
        yield cohort, 997786, view, r["futures"]


def profile(race):
    rows = []
    for cohort, domain, root, futures in views():
        seat, board = root["seat"], root["board"]
        target = root.get("target", root.get("settlement_vertex"))
        view = view_from_dict(root["observation"])
        assert view.player_id == seat
        geometry = BASE["layout"](view.board)
        assert root.get("layout", geometry) == geometry
        assert any(a.kind == "BUILD_SETTLEMENT" and a.target == target for a in view.legal_actions)
        base = price_waiting_cost(view, target)
        if "price" in root:
            assert ENCODE(asdict(base)) == ENCODE(root["price"])
        quote = race.price_army_race(view, target, base_price=base)
        own = next(p for p in view.players if p.player_id == seat)
        results = []
        for i, pair in enumerate(futures):
            a, b = pair["settlement"], pair["card"]
            assert a["deck"] == b["deck"] and pair["seed"] == _key(domain, board, seat, i, 1)
            assert all(x == y for x, y in zip(a["rolls"], b["rolls"]))
            assert a["points"][a["winner"]] >= 10 and b["points"][b["winner"]] >= 10
            results.append([int(a["winner"] == seat), int(b["winner"] == seat)])
        rows.append(
            {
                "cohort": cohort,
                "board": board,
                "seat": seat,
                "field": root.get("field", "peers"),
                "layout": geometry,
                "target": target,
                "turn": view.context.turn_number,
                "own_knights": own.played_knights,
                "max_rival_knights": max(p.played_knights for p in view.players if p != own),
                "priced_buys": base.buy_card,
                "priced_margin": base.margin,
                "army_buys": quote.buy_card,
                "army_quote": asdict(quote),
                "paired_wins_settle_card": results,
            }
        )
    assert len(rows) == len({r["layout"] for r in rows}) == len({r["board"] for r in rows}) == 150
    return rows


def summary(rows):
    result = {}
    for name in (
        "older_eight_futures",
        "expansion",
        "extension_priced_buys",
        "extension_sampled_settles",
    ):
        allowed = ("conditional", "waiting") if name == "older_eight_futures" else (name,)
        selected = [r for r in rows if r["cohort"] in allowed]
        metrics = []
        for r in selected:
            s, c = np.array(r["paired_wins_settle_card"]).sum(axis=0)
            metrics.append([s, c if r["priced_buys"] else s, c if r["army_buys"] else s])
        scores = np.array(metrics)
        depths = {len(r["paired_wins_settle_card"]) for r in selected}
        assert len(depths) == 1
        depth = depths.pop()
        rng = np.random.default_rng(99861645)
        sample = rng.integers(len(selected), size=(20000, len(selected)))
        comparisons = {}
        for arm, col in (("stock", 0), ("priced", 1)):
            deltas = 100 * (scores[:, 2] - scores[:, col]) / depth
            comparisons[arm] = {
                "win_difference_pp": float(deltas.mean()),
                "board_ci95_pp": np.quantile(deltas[sample].mean(axis=1), [0.025, 0.975]).tolist(),
            }
        result[name] = {
            "positions": len(selected),
            "pairs": len(selected) * depth,
            "priced_buys": sum(r["priced_buys"] for r in selected),
            "army_buys": sum(r["army_buys"] for r in selected),
            "changed_from_pricer": sum(r["army_buys"] != r["priced_buys"] for r in selected),
            "stock_priced_army_wins": scores.sum(axis=0).tolist(),
            "army_minus": comparisons,
        }
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("run", "verify"))
    args = p.parse_args()
    candidate = HERE.parent / "candidate.py"
    frozen = json.loads((HERE.parent / "championship/freeze.json").read_text())["files"]
    assert source_identity(candidate) == frozen[str(candidate.relative_to(STUDIES))]
    spec = importlib.util.spec_from_file_location("army_race_archive", candidate)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    rows = profile(mod)
    raw = b"".join(ENCODE(r) + b"\n" for r in rows)
    out = {
        "candidate_sha256": source_identity(candidate),
        "rows_sha256": hashlib.sha256(raw).hexdigest(),
        "cohorts": summary(rows),
    }
    path = HERE / "positions.jsonl.gz"
    stats = HERE / "summary.json"
    if args.phase == "run":
        path.write_bytes(gzip.compress(raw, mtime=0))
        stats.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
    else:
        assert raw == gzip.decompress(path.read_bytes()) and out == json.loads(stats.read_bytes())
    print(json.dumps(out))


if __name__ == "__main__":
    main()
