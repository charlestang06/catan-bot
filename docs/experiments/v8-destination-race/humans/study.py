"""Score public destination-race probabilities against subsequent human settlements."""

import argparse
import gzip
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner.destination_roads import _contest
from colonist_rl.planner.road_continuation import _distances
from colonist_rl.planner.opening_portfolios import _vertex_pips
from colonist_rl.settlement_sites import settlement_exclusion

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
sys.path[:0] = [str(HERE.parent / "forecast"), str(EXP / "v8-road-continuations/humans")]
import championship
from race import predict

DATA = HERE.parents[3] / "datasets/stac-decisions-v1"
KINDS = ("BUILD_ROAD", "BUILD_CITY", "BUY_DEVELOPMENT_CARD", "MARITIME_TRADE")
PATH = HERE / "decisions.jsonl.gz"


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def files(split):
    source = DATA / split
    manifest = json.loads((source / "manifest.json").read_bytes())
    for path, expected in manifest["file_sha256"].items():
        assert hashlib.sha256((source / path).read_bytes()).hexdigest() == expected
    games = defaultdict(list)
    with (
        gzip.open(source / "decisions.jsonl.gz", "rt") as fd,
        gzip.open(source / "labels.jsonl.gz", "rt") as fl,
    ):
        for d, l in zip(map(json.loads, fd), map(json.loads, fl), strict=True):
            assert d["id"] == l["id"]
            if d["kind"] == "ordinary":
                games[d["game_id"]].append((d, l))
    return games, {g["game_id"]: g["native_stop_reason"] == "terminal" for g in manifest["games"]}


def settlements(records):
    events = []
    for i, (d, l) in enumerate(records):
        v = d["observation"]["observation"]
        h = l["human_action"]
        move = (h["target"], v["player_id"]) if h and h["kind"] == "BUILD_SETTLEMENT" else None
        if i + 1 < len(records):
            nxt = records[i + 1][0]["observation"]["observation"]
            before = {b["vertex"] for b in v["buildings"]}
            additions = [
                (b["vertex"], b["owner"]) for b in nxt["buildings"] if b["vertex"] not in before
            ]
            assert len(additions) <= 1
            if move is not None:
                assert additions == [move]
            if additions:
                move = additions[0]
        if move is not None:
            events.append((i, v["context"]["turn_number"], *move))
    return events


def nominate(records, i):
    d, l = records[i]
    raw = d["observation"]["observation"]
    if (
        l["phase"] != "normal"
        or raw["context"]["kind"] != "PLAY_TURN"
        or not raw["context"]["has_rolled"]
        or raw["context"]["free_roads"]
    ):
        return
    current = view_from_dict(d["observation"])
    direct = [a.target for a in current.legal_actions if a.kind == "BUILD_SETTLEMENT"]
    pips = _vertex_pips(current, suppress_robber=False)
    if direct and any(a.kind in KINDS for a in current.legal_actions):
        site = max(direct, key=lambda v: (sum(pips[v]), -v))
        yield ("spending", i, current, site, 0, None)
    h = l["human_action"]
    if not h or h["kind"] != "BUILD_ROAD" or i + 1 >= len(records):
        return
    dnext = records[i + 1][0]
    nxt = view_from_dict(dnext["observation"])
    if (nxt.player_id, nxt.context.kind, nxt.context.turn_number, nxt.context.version) != (
        current.player_id,
        "PLAY_TURN",
        current.context.turn_number,
        current.context.version + 1,
    ):
        return
    edge = h["target"]
    assert set(nxt.roads) - set(current.roads) == {
        next(r for r in nxt.roads if r.edge == edge and r.owner == current.player_id)
    }
    if not nxt.players[nxt.player_id].settlements_left:
        return
    before = _distances(current, current.roads, 3)
    after = _distances(nxt, nxt.roads, 2)
    blocked = settlement_exclusion(nxt.board, nxt.buildings)
    sites = [v for v, n in after.items() if n < before.get(v, 4) and v not in blocked]
    if sites:
        site = min(sites, key=lambda v: (after[v], -sum(pips[v]), v))
        yield ("road", i + 1, nxt, site, after[site], edge)


def cases(split):
    games, terminal = files(split)
    result = []
    for name, records in games.items():
        claims = settlements(records)
        seen = set()
        first_menu = set()
        end = records[-1][0]["observation"]["observation"]["context"]["turn_number"]
        for i in range(len(records)):
            for family, root, v, site, dist, edge in nominate(records, i):
                seat, t = v.player_id, v.context.turn_number
                key = (family, seat, site)
                if family == "spending":
                    if (seat, t) in first_menu:
                        continue
                    first_menu.add((seat, t))
                if key in seen:
                    continue
                seen.add(key)
                area = {site, *(w for pair in v.board.edges if site in pair for w in pair)}
                p = predict(v, site)
                expected = [
                    p[k][(seat + j) % 4] for k in ("exact", "adjacent") for j in range(4)
                ] + [p["open"]]
                assert all(x >= 0 for x in expected) and abs(sum(expected) - 1) < 1e-6
                hit = next(
                    (
                        (idx, turn, vertex, q)
                        for idx, turn, vertex, q in claims
                        if idx >= root and turn < t + 8 and vertex in area
                    ),
                    None,
                )
                completed = terminal[name] or end >= t + 8
                # Keep all censored records identifiable independently of whether they had a hit.
                observed = (
                    (4 * int(hit[2] != site) + (hit[3] - seat) % 4 if hit else 8)
                    if completed
                    else None
                )
                result.append(
                    {
                        "split": split,
                        "game": name,
                        "cohort": family,
                        "version": v.context.version,
                        "turn": t,
                        "seat": seat,
                        "site": site,
                        "edge": edge,
                        "roads_remaining": dist,
                        "strict": records[root][0]["strict_public_prefix"],
                        "forecast": expected,
                        "geometry": _contest(v, [site]).get(site, (None, 0.0))[1],
                        "event": hit,
                        "observed": observed,
                        "complete": completed,
                        "root": records[root][0]["id"],
                    }
                )
    return result


def score_group(group, prior):
    metrics = defaultdict(list)
    for r in group:
        loc = r["observed"]
        for method, p in (("model", r["forecast"]), ("population", prior)):
            p = np.asarray(p)
            metrics[method + "/brier"].append(float(np.square(p - np.eye(9)[loc]).sum()))
            metrics[method + "/log_loss"].append(-math.log(max(1e-8, p[loc])))
            rival = float(p[[1, 2, 3, 5, 6, 7]].sum())
            metrics[method + "/rival_brier"].append((rival - (loc in (1, 2, 3, 5, 6, 7))) ** 2)
        metrics["geometry/rival_brier"].append((r["geometry"] - (loc in (1, 2, 3, 5, 6, 7))) ** 2)
    return {k: float(np.mean(v)) for k, v in metrics.items()}


def score(rows, cohort):
    group = [r for r in rows if r["cohort"] == cohort and r["complete"]]
    train = [r for r in group if r["split"] == "development"]
    test = [r for r in group if r["split"] == "holdout"]
    n = Counter(r["observed"] for r in train)
    prior = [(n[i] + 0.5) / (len(train) + 4.5) for i in range(9)]
    measured = score_group(test, prior)
    by_game = defaultdict(list)
    for r in test:
        by_game[r["game"]].append(r)
    sizes = np.array([len(g) for g in by_game.values()])
    delta = np.array(
        [
            (s["model/brier"] - s["population/brier"]) * len(g)
            for g in by_game.values()
            for s in [score_group(g, prior)]
        ]
    )
    rng = np.random.default_rng(811377)
    ids = rng.integers(0, len(sizes), (10000, len(sizes)))
    bins = []
    for lo, hi in [(0, 0.1), (0.1, 0.25), (0.25, 0.5), (0.5, 1.000001)]:
        bucket = [(r, sum(r["forecast"][i] for i in (1, 2, 3, 5, 6, 7))) for r in test]
        bucket = [(r, p) for r, p in bucket if lo <= p < hi]
        if bucket:
            bins.append(
                {
                    "lo": lo,
                    "hi": min(hi, 1),
                    "n": len(bucket),
                    "predicted": float(np.mean([p for _, p in bucket])),
                    "events": sum(r["observed"] in (1, 2, 3, 5, 6, 7) for r, _ in bucket),
                }
            )
    return {
        "development": len(train),
        "holdout": len(test),
        "games": len(by_game),
        "heldout_games": list(by_game),
        "censored": sum(r["cohort"] == cohort and not r["complete"] for r in rows),
        "strict_holdout": sum(r["strict"] for r in test),
        "events": dict(sorted(Counter(r["observed"] for r in test).items())),
        "mean_model": np.asarray([r["forecast"] for r in test]).mean(axis=0).tolist(),
        "baseline": prior,
        "metrics": measured,
        "model_minus_population_brier_ci95": np.quantile(
            delta[ids].sum(axis=1) / sizes[ids].sum(axis=1), [0.025, 0.975]
        ).tolist(),
        "rival_bins": bins,
    }


def championship_timings():
    # Event rows give purchase order and seat; only snake placements contain reliable coordinates.
    checksum = hashlib.sha256(championship.SOURCE.read_bytes()).hexdigest()
    assert (
        f"{checksum}  data/{championship.SOURCE.name}"
        in (championship.ARCHIVE / "CHECKSUMS.sha256").read_text().splitlines()
    )
    with gzip.open(championship.SOURCE, "rt") as f:
        meta, *games = map(json.loads, f)
    counts = Counter()
    for g in games:
        ev = g["events"]
        turns = championship.turn_groups(ev)
        counts["games"] += 1
        for i, (start, stop) in enumerate(turns):
            actions = ev[start:stop]
            road = next(
                (j for j, e in enumerate(actions) if e[:1] == ["build"] and e[2] == "road"), None
            )
            if road is None:
                continue
            who = actions[road][1]
            counts["turns_building_at_least_one_road"] += 1
            if ["build", who, "settlement"] in actions[road + 1 :]:
                counts["same_turn_settlement_after_first_road"] += 1
            if i + 3 >= len(turns):
                continue
            counts["with_three_complete_rival_turns"] += 1
            lo = turns[i + 1][0]
            hi = turns[i + 3][1]
            if any(e[0] == "build" and e[2] == "settlement" and e[1] != who for e in ev[lo:hi]):
                counts["rival_built_any_settlement_before_next_own_turn"] += 1
    return {"source": checksum, "counts": dict(counts)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("run", "check", "replay"))
    a = ap.parse_args()
    if a.mode in ("run", "replay"):
        generated = [r for split in ("development", "holdout") for r in cases(split)]
        raw = b"".join(encode(r) + b"\n" for r in generated)
        if a.mode == "run":
            PATH.write_bytes(gzip.compress(raw, mtime=0))
        else:
            assert gzip.decompress(PATH.read_bytes()) == raw
    rows = list(map(json.loads, gzip.decompress(PATH.read_bytes()).splitlines()))
    assert len({(r["cohort"], r["game"], r["seat"], r["site"]) for r in rows}) == len(rows)
    result = {
        "cohorts": {f: score(rows, f) for f in ("road", "spending")},
        "championship": championship_timings(),
        "sources": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (HERE / "PROTOCOL.md", Path(__file__), HERE.parent / "forecast/race.py", PATH)
        },
    }
    out = HERE / "summary.json"
    if a.mode == "run":
        out.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert encode(result) == encode(json.loads(out.read_bytes()))
    print(result, flush=True)


if __name__ == "__main__":
    main()
