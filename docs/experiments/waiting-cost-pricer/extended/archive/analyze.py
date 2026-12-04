"""Reprice previously published, paired purchase forks with the frozen policy."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import waiting_cost
from colonist_rl.race_action_effects import _key

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[2]
RNG_SEED = 997785903
BOOTSTRAPS = 10000
PRICER_HASH = "587f06140210beac2a0e9359c3a1df9cc1fcdaf180233636a598a131893fc208"
JOURNALS = [
    (
        "conditional",
        "v8-conditional-settlement/forks/boards.jsonl.gz",
        999243,
        8,
        56,
        "3d8efc1ba80ac7d9e60056567d4cf54d36544a7c8efde79c54da9e1310d0bbb4",
    ),
    (
        "waiting",
        "waiting-cost-pricer/forks/games.jsonl.gz",
        997781,
        8,
        43,
        "2fea9a5dd64595904edc6c0488482ccbc6fcab48b7369bb734eaeea95e91081f",
    ),
    (
        "expansion",
        "v8-expansion-choice/card-forks/boards.jsonl.gz",
        997431,
        4,
        20,
        "85c4881141fe179ecec2746bd62fad8ffb35d690b07dae6c9b1021aa225bb1e5",
    ),
]


def encode(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def layout(board):
    tiles = sorted((t.q, t.r, t.resource, t.number) for t in board.tiles)
    ports = sorted(
        (sorted(board.vertices[v] for v in p.vertices), p.resource or "ANY", p.ratio)
        for p in board.ports
    )
    return digest(encode([tiles, ports]))


def price_records():
    assert digest(Path(waiting_cost.__file__).read_bytes()) == PRICER_HASH
    records = []
    for source, path, domain, n, expected, journal_hash in JOURNALS:
        data = (STUDIES / path).read_bytes()
        assert digest(data) == journal_hash
        source_count = 0
        for row in map(json.loads, gzip.decompress(data).splitlines()):
            if not row.get("futures"):
                continue
            seat, board = row["seat"], row["board"]
            target = row.get("target", row.get("settlement_vertex"))
            view = view_from_dict(row["observation"])
            geometry = layout(view.board)
            assert view.player_id == seat and len(row["futures"]) == n
            assert row.get("layout", geometry) == geometry
            if "stock" in row:
                assert (row["stock"]["kind"], row["stock"]["target"]) == (
                    "BUILD_SETTLEMENT",
                    target,
                )
            quote = asdict(waiting_cost.price_waiting_cost(view, target))
            assert "price" not in row or encode(quote) == encode(row["price"])
            assert quote["buy_card"] == (quote["margin"] > 1 / 32)
            premiums = {
                face: p * (quote["card_type_values"][face] - quote["settle_value"])
                for face, p in quote["draw_probabilities"].items()
                if p
            }
            assert abs(sum(premiums.values()) - quote["margin"]) < 1e-12
            trials = []
            recovery_turns, observed_draws = [], []
            for i, pair in enumerate(row["futures"]):
                card, settle = pair["card"], pair["settlement"]
                assert pair["seed"] == _key(domain, board, seat, i, 1)
                assert card["deck"] == settle["deck"]
                assert all(a == b for a, b in zip(card["rolls"], settle["rolls"]))
                assert all(arm["points"][arm["winner"]] >= 10 for arm in (settle, card))
                trials.append((int(card["winner"] == seat), int(settle["winner"] == seat)))
                if "site" in card:
                    site = card["site"]
                    recovery_turns.append(
                        site["turn"] if site and site["status"] == "exact_focal" else None
                    )
                if "card_drawn" in card:
                    observed_draws.append([card["card_drawn"], *trials[-1]])
            wins, stock = map(sum, zip(*trials, strict=True))
            actor = next(player for player in view.players if player.player_id == seat)
            records.append(
                {
                    "source": source,
                    "board": board,
                    "layout": geometry,
                    "seat": seat,
                    "field": row.get("field", "peers"),
                    "target": target,
                    "turn": view.context.turn_number,
                    "points": view.own_victory_points,
                    "knights_played": actor.played_knights,
                    "army_held": actor.has_largest_army,
                    "rival_knights_max": max(
                        p.played_knights for p in view.players if p.player_id != seat
                    ),
                    "longest_road": actor.longest_road,
                    "hand": view.hand,
                    "pairs": n,
                    "card_wins": wins,
                    "settle_wins": stock,
                    "card_only_wins": trials.count((1, 0)),
                    "settle_only_wins": trials.count((0, 1)),
                    "card_line_exact_site_turns": recovery_turns or None,
                    "first_draw_and_paired_wins": observed_draws or None,
                    "price": quote,
                    "premium_by_face": premiums,
                }
            )
            source_count += 1
        assert source_count == expected
    assert len({r["board"] for r in records}) == len({r["layout"] for r in records}) == len(records)
    return records


def describe(rows):
    indices = np.random.default_rng(RNG_SEED).integers(len(rows), size=(BOOTSTRAPS, len(rows)))
    counts = Counter()
    for r in rows:
        for k in ("pairs", "card_wins", "settle_wins", "card_only_wins", "settle_only_wins"):
            counts[k] += r[k]
        counts["chosen_wins"] += r["card_wins"] if r["price"]["buy_card"] else r["settle_wins"]
    difference = np.array([(r["card_wins"] - r["settle_wins"]) / r["pairs"] for r in rows])
    buy = np.array([r["price"]["buy_card"] for r in rows])
    metrics = {}
    for name, values in (
        ("card_minus_settle", difference),
        ("chosen_minus_settle", difference * buy),
    ):
        lo, hi = np.quantile(values[indices].mean(axis=1), (0.025, 0.975))
        metrics[name + "_pp"] = {"mean": 100 * values.mean(), "low": 100 * lo, "high": 100 * hi}
    return {"positions": len(rows), "card_calls": int(sum(buy)), **counts, **metrics}


def ranks(values):
    _, inverse, counts = np.unique(values, return_inverse=True, return_counts=True)
    return (np.cumsum(counts) - (counts - 1) / 2)[inverse]


def rank_association(rows):
    margin = np.array([r["price"]["margin"] for r in rows])
    gain = np.array([(r["card_wins"] - r["settle_wins"]) / r["pairs"] for r in rows])

    def coefficient(x, y):
        a, b = ranks(x), ranks(y)
        a -= a.mean()
        b -= b.mean()
        return float(a @ b / np.sqrt((a @ a) * (b @ b)))

    indices = np.random.default_rng(RNG_SEED).integers(len(rows), size=(BOOTSTRAPS, len(rows)))
    draws = [coefficient(margin[i], gain[i]) for i in indices]
    lo, hi = np.quantile(draws, (0.025, 0.975))
    return {"spearman": coefficient(margin, gain), "low": lo, "high": hi}


def summarize(rows):
    primary = [r for r in rows if r["pairs"] == 8]
    groups = {
        "eight_pairs": primary,
        "including_four_pair_pilot": rows,
        **{name: [r for r in rows if r["source"] == name] for name, *_ in JOURNALS},
        "eight_pairs_card": [r for r in primary if r["price"]["buy_card"]],
        "eight_pairs_settle": [r for r in primary if not r["price"]["buy_card"]],
    }
    for name, lo, hi in (
        ("up_to_minus_half", -np.inf, -0.5),
        ("minus_half_to_quarter", -0.5, -0.25),
        ("minus_quarter_to_cutoff", -0.25, 1 / 32),
        ("above_cutoff", 1 / 32, np.inf),
    ):
        groups[name] = [r for r in primary if lo < r["price"]["margin"] <= hi]
    leaders = Counter()
    threshold_dependent = Counter()
    for r in groups["eight_pairs_card"]:
        premiums = r["premium_by_face"]
        leaders[max(premiums, key=premiums.get)] += 1
        for face, gain in premiums.items():
            if r["price"]["margin"] - gain <= 1 / 32:
                threshold_dependent[face] += 1
    return {
        "pricer_sha256": PRICER_HASH,
        "groups": {k: describe(v) for k, v in groups.items() if v},
        "rank_association": {
            k: rank_association(groups[k])
            for k in ("eight_pairs", "conditional", "waiting", "including_four_pair_pilot")
        },
        "largest_contribution_on_card_calls": leaders,
        "calls_below_cutoff_if_face_at_settle_value": threshold_dependent,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("write", "verify"))
    args = parser.parse_args()
    rows = price_records()
    outputs = {
        "positions.jsonl.gz": gzip.compress(b"".join(encode(r) + b"\n" for r in rows), mtime=0),
        "summary.json": (
            json.dumps(summarize(rows), sort_keys=True, indent=2, allow_nan=False) + "\n"
        ).encode(),
    }
    for filename, content in outputs.items():
        path = HERE / filename
        if args.mode == "write":
            path.write_bytes(content)
        elif path.read_bytes() != content:
            raise RuntimeError(f"Verification failed for {filename}")
    print(f"{args.mode}: {len(rows)} positions, {sum(r['pairs'] for r in rows)} pairs")
