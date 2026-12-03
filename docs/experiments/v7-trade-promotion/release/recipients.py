"""Compare installed recipient decisions against the fit and validation records."""

import argparse
import gzip
import inspect
import json
from pathlib import Path

import numpy as np
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.learned_trade import LearnedTradePlanner
from colonist_rl.planner.trade_recipient import _candidates, _features

HERE = Path(__file__).resolve().parent
PARTNER = HERE.parent / "partner"


def verify(panel):
    model = json.loads((PARTNER / "coefficients.json").read_text())
    matches = {"boards": 0, "offers": 0, "alternatives": 0, "redirected": 0}
    with gzip.open(PARTNER / f"{panel}.jsonl.gz", "rt") as stream:
        for board in map(json.loads, stream):
            matches["boards"] += 1
            for position in board["origins"]:
                view = view_from_dict(position["observation"])
                original = LearnedTradePlanner().propose(view)
                assert [
                    original.recipient,
                    list(original.give),
                    list(original.receive),
                ] == position["original"]
                choices = _candidates(view, original)
                assert [offer.recipient for offer in choices] == [
                    r["recipient"] for r in position["rows"]
                ]
                expected_inputs = np.asarray([r["features"] for r in position["rows"]])
                np.testing.assert_allclose(
                    [_features(view, o) for o in choices], expected_inputs, rtol=0, atol=1e-12
                )
                logits = (expected_inputs - model["center"]) / model["scale"] @ model[
                    "slope"
                ] + model["intercept"]
                probabilities = 1 / (1 + np.exp(-np.clip(logits, -40, 40)))
                best, before = int(np.argmax(probabilities)), choices.index(original)
                expected = (
                    choices[best]
                    if probabilities[best] - probabilities[before] >= 0.10
                    else original
                )
                assert PlannerPolicy().propose(view) == expected
                matches["offers"] += 1
                matches["alternatives"] += len(choices)
                matches["redirected"] += expected != original
    return matches


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    assert Path(inspect.getfile(PlannerPolicy)).resolve().is_relative_to(args.source.resolve())
    assert PlannerPolicy().trade_identity == "protected-pricing+learned-terms+recipient-logistic-v1"
    result = {panel: verify(panel) for panel in ("fit", "validation")}
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result)
