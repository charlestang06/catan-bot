"""Look for public card proofs in STAC menus and time the rule on all eligible views."""

import argparse
import gzip
import json
import platform
from collections import Counter
from dataclasses import asdict
from statistics import median
from time import perf_counter_ns, process_time_ns

from cards import HERE, OLD, already_winning, card_choices, enhanced, prior_proof

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker


def evaluate(view, stock, policy, extended):
    choices = card_choices(view) if extended else ()
    if not choices and (extended or not OLD["eligible"](view)):
        return "ineligible", None
    if already_winning(view, stock, policy._finisher):
        return "protected", None
    previous = prior_proof(view, stock) if OLD["eligible"](view) else None
    proof = previous or (enhanced(view, choices, stock) if extended else None)
    return (proof.source if proof else "no_proof"), proof


def records(path):
    with gzip.open(path, "rt") as source:
        yield from map(json.loads, source)


def audit(timing):
    folders = HERE.parents[3] / "datasets/stac-decisions-v1"
    rows, times, cohorts = [], [], {}
    for split in ("development", "holdout"):
        counts = Counter()
        labels = {r["id"]: r for r in records(folders / split / "labels.jsonl.gz")}
        for row in records(folders / split / "decisions.jsonl.gz"):
            if row["kind"] != "ordinary":
                continue
            raw = row["observation"]["observation"]
            ctx = raw["context"]
            if (
                ctx["kind"] != "PLAY_TURN"
                or not ctx["has_rolled"]
                or ctx["free_roads"]
                or ctx["offer"]
                or ctx["turn_owner"] != raw["player_id"]
            ):
                continue
            counts["postroll"] += 1
            view = view_from_dict(row["observation"])
            if not 6 <= view.own_victory_points < 10:
                continue
            counts["at_six_to_nine"] += 1
            choices = card_choices(view)
            if not choices:
                continue
            kinds = sorted({a.kind for a in choices})
            counts["eligible"] += 1
            counts.update(kinds)
            policy = PlannerPolicy()
            stock = policy.act(view)
            results = {
                name: evaluate(view, stock, policy, on)
                for name, on in (("previous", False), ("extended", True))
            }
            name, proof = results["extended"]
            counts[name] += 1
            record = {
                "game": row["game_id"],
                "frame": row["id"],
                "split": split,
                "points": view.own_victory_points,
                "kinds": kinds,
                "human": labels[row["id"]]["human_action"],
                "stock": asdict(stock),
                "previous": results["previous"][0],
                "extended": name,
                "proof": asdict(proof) if proof else None,
            }
            rows.append(record)
            if timing:
                by_arm = {}
                timings = {k: [[], []] for k in results}
                for i in range(5):
                    for arm in tuple(results) if i % 2 == 0 else reversed(tuple(results)):
                        c, w = process_time_ns(), perf_counter_ns()
                        ans = evaluate(view, stock, policy, arm == "extended")
                        timings[arm][0].append((process_time_ns() - c) / 1e6)
                        timings[arm][1].append((perf_counter_ns() - w) / 1e6)
                        assert ans == results[arm]
                for arm, pair in timings.items():
                    by_arm[arm] = {
                        k: round(median(vals), 3)
                        for k, vals in zip(("cpu_ms", "wall_ms"), pair, strict=True)
                    }
                times.append({"frame": row["id"], **by_arm})
        cohorts[split] = dict(counts)
    return {"cohorts": cohorts, "eligible": rows}, {
        "machine": platform.machine(),
        "rounds": 5,
        "times": times,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("op", choices=["run", "check"])
    args = parser.parse_args()
    _configure_worker()
    result, timing = audit(args.op == "run")
    output = HERE / "human-menus.json"
    raw = json.dumps(result, indent=2) + "\n"
    if args.op == "run":
        output.write_text(raw)
        (HERE / "timings.json").write_text(json.dumps(timing, indent=2) + "\n")
    else:
        assert raw == output.read_text()
    print(result["cohorts"])
