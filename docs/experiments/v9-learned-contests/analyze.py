"""Summarize verified production blocks and count completed focal claims."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from summarize import summarize

from colonist_rl.v9_research import check_block, digest, read


def analyze(panel, cache):
    summary = summarize(panel, cache)
    manifest = read(panel / "manifest.json")
    spec = manifest["spec"]
    artifacts = read(panel / "results.json")["artifacts"]
    by_arm = {}
    for arm, policy in spec["arms"].items():
        rows = []
        for board in spec["boards"]:
            binding = {
                "identity": manifest["identity"],
                "policy": policy,
                "board": board,
                "opponents": spec["opponent_lineup"],
                "max_game_steps": spec["max_game_steps"],
            }
            key = artifacts[f"{arm}/{board}"]
            assert digest(binding) == key
            block = read(cache / f"{key}.json")
            check_block(block, binding)
            rows.extend(sorted(block["rows"], key=lambda g: g["seat"]))
        by_arm[arm] = rows
        claims = [c for game in rows for c in game["settlement_claims"]]
        counts = Counter(c["threat"] for c in claims)
        summary["statistics"][arm].update(
            post_setup_settlements=len(claims),
            contested=counts["direct"] + counts["one_road"],
            direct=counts["direct"],
            one_road=counts["one_road"],
        )
    summary["paired"] = {}
    nboards = len(spec["boards"])
    draws = np.random.default_rng(172950).integers(nboards, size=(20000, nboards))
    for reference in ("stock", "fixed"):
        pairs = list(zip(by_arm[reference], by_arm["learned"], strict=True))
        claim_diffs, win_diffs = [], []
        timing, examples = Counter(), []
        for base, learned in pairs:
            assert (base["board_seed"], base["seat"]) == (learned["board_seed"], learned["seat"])
            lclaims, bclaims = (g["settlement_claims"] for g in (learned, base))
            claimed_by_base = {c["site"]: c for c in bclaims}
            for c in lclaims:
                if not c["threat"]:
                    continue
                other = claimed_by_base.get(c["site"])
                if other is None:
                    relation = "only_learned"
                elif c["turn"] == other["turn"]:
                    relation = "same_turn"
                else:
                    relation = "earlier" if c["turn"] < other["turn"] else "later"
                timing[relation] += 1
                if relation in {"earlier", "only_learned"}:
                    examples.append(
                        {
                            "board": base["board_seed"],
                            "seat": base["seat"],
                            "site": c["site"],
                            "learned_turn": c["turn"],
                            "threat": c["threat"],
                            "other_turn": other["turn"] if other else None,
                            "learned_win": learned["won"],
                            "other_win": base["won"],
                        }
                    )
            claim_diffs.append(
                sum(bool(c["threat"]) for c in lclaims) - sum(bool(c["threat"]) for c in bclaims)
            )
            if all(
                type(g["won"]) is bool and g["terminated"] and not g["truncated"]
                for g in (learned, base)
            ):
                win_diffs.append(int(learned["won"]) - int(base["won"]))

        def ci(values):
            per_board = np.asarray(values).reshape(-1, 4).mean(1)
            return np.quantile(per_board[draws].mean(1), [0.025, 0.975]).tolist()

        resolved = len(win_diffs) == len(pairs)
        summary["paired"][reference] = {
            "unresolved_pairs": len(pairs) - len(win_diffs),
            "wins_gained": win_diffs.count(1) if resolved else None,
            "wins_lost": win_diffs.count(-1) if resolved else None,
            "win_difference_95": ci(win_diffs) if resolved else None,
            "contested_difference_per_game": np.mean(claim_diffs),
            "contested_difference_per_game_95": ci(claim_diffs),
            "learned_contested_claim_timing": dict(timing),
            "earlier_or_unique_learned_sites": examples,
        }
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("panel", "cache", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(analyze(args.panel, args.cache), indent=2) + "\n")
