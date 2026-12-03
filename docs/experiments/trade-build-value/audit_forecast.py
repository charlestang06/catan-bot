"""Compare public prefix inference against independently counted real actions and grants."""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import numpy as np
from forecast import PARAMETERS, PublicPrefixTracker, probabilities_from_prefix

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.simulator import corrected_game

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIRST_BOARD = 1989726100


@dataclass
class Counts:
    rolls: int = 0
    roads: int = 0
    settlements: int = 0
    cities: int = 0
    buys: int = 0


def check_game(board):
    env = corrected_game(cache_observations=True)
    v = env.reset(board)
    players = [HeuristicPolicy(seed=board + i) for i in range(4)]
    trackers = [PublicPrefixTracker() for _ in players]
    counted = [Counts() for _ in players]
    window_turn = None
    receipts = spends = exchanges = 0
    totals = Counter()
    while True:
        p, ctx = v.player_id, v.context
        tally, tracker = counted[p], trackers[p]
        tracker.observe(v)
        if ctx.kind == "PLAY_TURN" and ctx.has_rolled and ctx.actor == ctx.turn_owner:
            expected = (
                tally.rolls,
                tally.roads - 2,
                tally.settlements,
                tally.cities,
                tally.buys,
                receipts,
                spends,
                exchanges,
            )
            actual = tracker.prefix(v)
            totals["normal_windows"] += 1
            totals["capped_suffix_windows"] += len(v.events) == 64
            if actual is None:
                totals["unavailable"] += 1
            else:
                if expected != actual:
                    raise ValueError((board, ctx.version, expected, actual))
                totals["all_eight_exact"] += 1
            if window_turn != ctx.turn_number:
                window_turn = ctx.turn_number
                totals["first_windows"] += 1
                if actual is not None:
                    totals["first_all_eight_exact"] += 1
                # Exercise normal paid and rejected traffic on public candidate terms.
                pay = max(range(5), key=v.hand.__getitem__)
                want = min((r for r in range(5) if r != pay), key=v.hand.__getitem__)
                if v.hand[pay] and ctx.eligible_partners:
                    partner = ctx.eligible_partners[ctx.turn_number % len(ctx.eligible_partners)]
                    offer = TradeOffer(
                        f"a-{ctx.version}",
                        p,
                        partner,
                        tuple(int(j == pay) for j in range(5)),
                        tuple(int(j == want) for j in range(5)),
                    )
                    v = env.offer_trade(offer)
                    continue
        action = players[p].act(v)
        kind = action.kind
        start_hand = sum(v.hand)
        # Oracle consumes the action interface and the owner's realized receipt.
        # It never reads simulator private state, the event tail, or a future action.
        result = env.step(action)
        if kind == "ROLL":
            tally.rolls += 1
        if kind in ("ROLL", "PLAY_YEAR_OF_PLENTY"):
            receipts += sum(env.observe(p).hand) - start_hand
            if kind == "PLAY_YEAR_OF_PLENTY":
                totals["year_of_plenty"] += 1
        if kind in ("BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"):
            if kind == "BUILD_ROAD":
                tally.roads += 1
                totals["free_road"] += int(ctx.free_roads > 0)
            elif kind == "BUILD_SETTLEMENT":
                tally.settlements += 1
            elif kind == "BUILD_CITY":
                tally.cities += 1
                tally.settlements -= 1
            else:
                tally.buys += 1
            if not ctx.kind.startswith("BUILD_INITIAL_"):
                spends += 1
        if kind in ("MARITIME_TRADE", "ACCEPT_TRADE"):
            exchanges += 1
            totals[kind] += 1
        if kind == "REJECT_TRADE":
            totals[kind] += 1
        if kind == "END_TURN":
            receipts = spends = exchanges = 0
        if result.truncated:
            raise ValueError("unfinished validation game")
        if result.terminated:
            return totals
        v = result.observation


def capture_coverage():
    by_game = {}
    source = ROOT / "datasets/stac-decisions-v1/development/decisions.jsonl.gz"
    # Use native views only; directed wire decisions can repeat or precede a saved view.
    with gzip.open(source, "rt") as lines:
        for row in map(json.loads, lines):
            if row["kind"] == "ordinary":
                by_game.setdefault(row["game_id"], []).append(view_from_dict(row["observation"]))
    counts = Counter()
    for views in by_game.values():
        trackers = [PublicPrefixTracker() for _ in range(4)]
        used = set()
        for v in sorted(views, key=lambda view: view.context.version):
            t = trackers[v.player_id]
            t.observe(v)
            ctx = v.context
            if (
                ctx.kind == "PLAY_TURN"
                and ctx.has_rolled
                and ctx.turn_owner == ctx.actor == v.player_id
            ):
                counts["native_windows"] += 1
                known = t.prefix(v) is not None
                counts["known_windows"] += known
                if ctx.turn_number not in used:
                    used.add(ctx.turn_number)
                    counts["first_windows"] += 1
                    counts["known_first_windows"] += known
    return dict(counts)


def championship_parity():
    folder = PARAMETERS.parent
    spec = spec_from_file_location("champs_study_for_audit", folder / "study.py")
    archived = module_from_spec(spec)
    sys.modules[spec.name] = archived
    spec.loader.exec_module(archived)
    ids = set(json.loads((folder / "split.json").read_bytes())["development"])
    params = json.loads(PARAMETERS.read_bytes())
    rows = []
    with gzip.open(ROOT / archived.PROTOCOL["source"], "rt") as lines:
        next(lines)
        for game in map(json.loads, lines):
            if game["id"] in ids:
                rows.extend(archived.extract(game)[0])
    x, _ = archived.arrays(rows)
    err = {}
    for mode, name in (("terms", "terms"), ("history", "terms_and_prefix")):
        weights = np.asarray(params[name]["weights"])
        expected = archived.probabilities(x[:, : len(weights)], weights)
        actual = np.vstack(
            [
                probabilities_from_prefix(
                    [
                        (
                            tuple(row.outgoing.count(r) for r in archived.RESOURCES),
                            tuple(row.incoming.count(r) for r in archived.RESOURCES),
                        )
                    ],
                    mode,
                    row.prefix,
                )
                for row in rows
            ]
        )
        err[mode] = float(np.max(np.abs(actual - expected)))
        np.testing.assert_allclose(expected, actual, rtol=1e-12, atol=1e-12)
    return {
        "development_boards": len(ids),
        "development_offers": len(rows),
        "max_probability_error": err,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "feature-audit.json")
    args = parser.parse_args()
    seeds = list(range(FIRST_BOARD, FIRST_BOARD + 8))
    per_board = {str(b): dict(check_game(b)) for b in seeds}
    totals = sum((Counter(x) for x in per_board.values()), Counter())
    data = {
        "native_game_checks": dict(sorted(totals.items())),
        "native_per_board": per_board,
        "stac_development_coverage": capture_coverage(),
        "championship": championship_parity(),
        "inference_sha256": sha256((HERE / "forecast.py").read_bytes()).hexdigest(),
    }
    args.out.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    print(data["native_game_checks"], data["stac_development_coverage"], data["championship"])


if __name__ == "__main__":
    main()
