"""Compute nine public offer features under both archived planner packages."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SAVED = HERE.parents[1] / "trade-build-value/intervention/roots.jsonl.gz"


def vectors():
    sys.path.insert(0, str(HERE.parent / "model"))
    from colonist_rl.adapters.observation_io import view_from_dict
    from colonist_rl.contracts import TradeOffer
    from colonist_rl.planner import PlannerPolicy
    from pass_model import FEATURES, features

    data = []
    with gzip.open(SAVED, "rt") as stream:
        for record in map(json.loads, stream):
            if not record["qualified"]:
                continue
            v = view_from_dict(record["view"])
            for name in ("learned", "full"):
                terms = record["offers"][name]
                trade = TradeOffer(
                    "historical",
                    v.player_id,
                    terms["recipient"],
                    tuple(terms["give"]),
                    tuple(terms["receive"]),
                )
                data.append(features(v, trade))
    return dict(planner=PlannerPolicy().identity, features=FEATURES, data=data)


def compare():
    targets = [
        ROOT / "runs/second-tournament-replay/policy/src",
        ROOT / "runs/trade-pass-value/default-target/src",
    ]
    outputs = []
    for target in targets:
        env = dict(os.environ, PYTHONPATH=str(target), PYTHONDONTWRITEBYTECODE="1")
        prints = subprocess.check_output(
            [sys.executable, str(Path(__file__).resolve()), "vectors"], env=env
        )
        outputs.append(json.loads(prints))
    a, b = outputs
    assert (a["planner"], b["planner"]) == ("public-planner-v5", "public-planner-v6")
    assert a["features"] == b["features"] and len(a["data"]) == len(b["data"]) == 78
    maximum = [
        max(abs(row[i] - other[i]) for row, other in zip(a["data"], b["data"], strict=True))
        for i in range(len(a["features"]))
    ]
    result = dict(
        source_sha256=hashlib.sha256(SAVED.read_bytes()).hexdigest(),
        positions=39,
        prices=78,
        versions=[a["planner"], b["planner"]],
        maximum_absolute_difference=dict(zip(a["features"], maximum, strict=True)),
        identical_vectors=sum(x == y for x, y in zip(a["data"], b["data"], strict=True)),
    )
    (HERE / "feature-parity.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result["identical_vectors"], "identical historical offer vectors out of 78")


if __name__ == "__main__":
    if sys.argv[1:] == ["vectors"]:
        print(json.dumps(vectors()))
    else:
        compare()
