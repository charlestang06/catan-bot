"""Describe matched purchase outcomes by two registered pre-purchase opportunities."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import DEVELOPMENT_CARDS, RESOURCES
from colonist_rl.planner.road_plan_value import board_production, maritime_ratios

HERE = Path(__file__).resolve().parent
FORKS = HERE.parent / "forks"
SEED = 6792011


def features(view, target):
    focal = next(p for p in view.players if p.player_id == view.player_id)
    incumbents = [p for p in view.players if p.has_largest_army]
    assert len(incumbents) <= 1
    held = view.development[DEVELOPMENT_CARDS.index("KNIGHT")]
    threshold = max(3, incumbents[0].played_knights + 1) if incumbents else 3
    homes = [b.vertex for b in view.buildings if b.owner == view.player_id]
    ports = board_production(view.board).ports
    current = maritime_ratios(ports, homes)
    after = maritime_ratios(ports, [*homes, target])
    better = [res for res, a, b in zip(RESOURCES, current, after, strict=True) if a > b]
    return {
        "played_knights": focal.played_knights,
        "held_knights": held,
        "incumbent": incumbents[0].player_id if incumbents else None,
        "knight_threshold": threshold if not focal.has_largest_army else None,
        "one_more_knight": not focal.has_largest_army
        and focal.played_knights + held == threshold - 1,
        "improves_maritime": bool(better),
        "improved_resources": better,
    }


def root(row):
    view = view_from_dict(row["observation"])
    target = row["target"]
    assert row["seat"] == view.player_id and any(
        a.kind == "BUILD_SETTLEMENT" and a.target == target for a in view.legal_actions
    )
    flags = features(view, target)
    settlement_wins = card_wins = gains = losses = 0
    for f in row["futures"]:
        settlement, card = (f[arm]["winner"] == view.player_id for arm in ("settlement", "card"))
        settlement_wins += settlement
        card_wins += card
        gains += card and not settlement
        losses += settlement and not card
    return {
        "board": row["board"],
        "target": target,
        **flags,
        "pairs": len(row["futures"]),
        "stock_settlement_wins": settlement_wins,
        "card_wins": card_wins,
        "gains": gains,
        "losses": losses,
    }


def score(rows):
    count_fields = ("pairs", "stock_settlement_wins", "card_wins", "gains", "losses")
    out = {"boards": len(rows), **{f: sum(r[f] for r in rows) for f in count_fields}}
    if not rows:
        return {**out, "delta_pp": None, "paired_board_ci95_pp": None}
    effects = [(r["card_wins"] - r["stock_settlement_wins"]) / r["pairs"] for r in rows]
    draws = np.random.default_rng(SEED).choice(effects, (20000, len(rows))).mean(axis=1)
    return {
        **out,
        "delta_pp": 100 * float(np.mean(effects)),
        "paired_board_ci95_pp": (100 * np.quantile(draws, [0.025, 0.975])).tolist(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("record", "score"))
    args = parser.parse_args()
    raw = gzip.decompress((FORKS / "boards.jsonl.gz").read_bytes())
    data = list(map(json.loads, raw.splitlines()))
    enrolled = [root(r) for r in data if r["futures"]]
    assert len(enrolled) == len({r["board"] for r in enrolled})
    assert all(r["pairs"] == 8 for r in enrolled)
    journal_sha = hashlib.sha256(raw).hexdigest()
    assert journal_sha == json.loads((FORKS / "summary.json").read_bytes())["journal_sha256"]
    digest = hashlib.sha256((HERE / "PROTOCOL.md").read_bytes()).hexdigest()
    result = {
        "protocol_sha256": digest,
        "fork_journal_sha256": journal_sha,
        "screened_boards": len(data),
        "all": score(enrolled),
        "by_feature": {
            f: {
                key: score([r for r in enrolled if r[f] == active])
                for key, active in (("present", True), ("absent", False))
            }
            for f in ("one_more_knight", "improves_maritime")
        },
        "boards": enrolled,
    }
    path = HERE / "strata-summary.json"
    if args.phase == "record":
        path.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(path.read_bytes())
    print(json.dumps(result["by_feature"]))


if __name__ == "__main__":
    main()
