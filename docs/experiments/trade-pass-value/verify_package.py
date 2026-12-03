"""Check the installed v6 learned proposer against the frozen research implementation."""

import argparse
from collections import Counter
import gzip
from hashlib import sha256
import inspect
import json
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE / "default"))
import run as native
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner import learned_trade as installed
from learned_trade import LearnedFallbackPolicy

SLOTS = {
    "smoke": [(199106900, s) for s in range(4)],
    "confirmation": [(199107000, 0), (199107001, 3)],
    "replication": [(199109000, 2), (199109001, 1)],
}


def corpus():
    trained = ROOT / "docs/experiments/trade-scorer-replay/learned-choice.json"
    assert list(installed._WEIGHTS) == json.loads(trained.read_bytes())["weights"]
    counts = Counter()
    policies = {}
    for part in ("development", "holdout"):
        path = ROOT / "datasets/stac-decisions-v1" / part / "decisions.jsonl.gz"
        with gzip.open(path, "rt") as stream:
            for row in map(json.loads, stream):
                view = view_from_dict(row["observation"])
                key = row["game_id"], view.player_id
                if key not in policies:
                    policies[key] = (installed.LearnedTradePlanner(), LearnedFallbackPolicy())
                package, frozen = policies[key]
                proposed = package.propose(view)
                assert proposed == frozen.propose(view), row["id"]
                counts["views"] += 1
                if proposed is not None:
                    label = "fallback" if proposed.offer_id.startswith("choice-") else "protected"
                    counts[label] += 1
                if row["kind"] == "ordinary":
                    # Warm both finish caches as the normal driver does even
                    # though the corpus records the human's next action.
                    assert package.act(view) == frozen.act(view), row["id"]
                    counts["ordinary_actions"] += 1
    assert counts["views"] == 2962 and counts["ordinary_actions"] == 2823
    return dict(counts)


def trajectory(panel, board, seat):
    archive = HERE / "default" / panel / "cases.jsonl.gz"
    if archive.exists():
        with gzip.open(archive, "rt") as stream:
            saved = next(
                r["arms"]["learned"]
                for r in map(json.loads, stream)
                if (r["board"], r["seat"]) == (board, seat)
            )
    else:
        saved = native.read(native.cache_path(board, seat, "learned"))["run"]
    slot = next(s for s in native.BOARDS[str(board)]["slots"] if s["seat"] == seat)
    with patch.object(native, "LearnedFallbackPolicy", installed.LearnedTradePlanner):
        current = native.simulate(board, slot, "learned")
    current = json.loads(json.dumps(current))
    for game in (saved, current):
        for window in game["windows"]:
            window.pop("ms")
    assert current == saved, (board, seat)
    return dict(
        board=board,
        seat=seat,
        trace=saved["trace"],
        winner=saved["winner"],
        windows=len(saved["windows"]),
        turns=saved["turns"],
    )


def main(stage):
    assert installed.LearnedTradePlanner.act is PlannerPolicy.act
    assert PlannerPolicy().identity == "public-planner-v6"
    source = Path(inspect.getfile(installed))
    result = {"module_sha256": sha256(source.read_bytes()).hexdigest()}
    if stage == "corpus":
        result["human_replay_parity"] = corpus()
    else:
        result["terminal_trajectories"] = [trajectory(stage, b, s) for b, s in SLOTS[stage]]
    (HERE / f"package-{stage}.json").write_text(json.dumps(result, indent=2) + "\n")
    print(stage, result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["corpus", *SLOTS])
    main(parser.parse_args().stage)
