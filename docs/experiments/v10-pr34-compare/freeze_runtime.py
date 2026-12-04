"""Bind all four named players and the preregistered inputs to one exact playing source."""

import hashlib
import json
import subprocess
from pathlib import Path

from colonist_rl.dynamic_play import dynamic_v9_identity, dynamic_v9_player
from colonist_rl.planner.v9_presets import HAND_FORECAST_PRESETS
from colonist_rl.v9_research import identity, validate

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SOURCE = "a557dbf9654178d6b7f5edf34b9dd8a517d32a20"


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def main():
    subprocess.run(
        ["git", "diff", "--quiet", SOURCE, "--", "src/colonist_rl", "pyproject.toml", "uv.lock"],
        cwd=REPO,
        check=True,
    )
    inputs = json.loads((HERE / "design.json").read_bytes())
    for f in inputs["fields"]:
        path = HERE / "inputs" / (f + ".json")
        assert sha(path) == inputs["manifests_sha256"][f]
        assert validate(json.loads(path.read_bytes()))["arms"] == inputs["arms"]
    routes = {}
    for arm, name in inputs["arms"].items():
        player = dynamic_v9_player(name)
        routes[arm] = {
            "selector": name,
            "identity": dynamic_v9_identity(name),
            "stock_class": type(player.stock).__module__ + "." + type(player.stock).__qualname__,
            "market_class": type(player).__module__ + "." + type(player).__qualname__,
            "forecast": name in HAND_FORECAST_PRESETS,
        }
    assert [k for k, v in routes.items() if v["forecast"]] == ["forecast", "forecast_ladder"]
    assert (
        routes["reference"]["stock_class"]
        == routes["ladder"]["stock_class"]
        == routes["forecast_ladder"]["stock_class"]
    )
    assert routes["forecast"]["stock_class"] != routes["ladder"]["stock_class"]
    assert dynamic_v9_identity("v10") == routes["forecast"]["identity"]
    paths = (
        "design.json",
        "screening-rule.json",
        "prior-board-ids.json",
        "design.py",
        "freeze_runtime.py",
    )
    record = {
        "role": "development",
        "source_commit": SOURCE,
        "runtime": identity(),
        "frozen_inputs": {n: sha(HERE / n) for n in paths},
        "selectors": routes,
        "candidate_selection": "Apply screening-rule.json to all 288 full games in one look; only independent confirmation can support a new release. For an advancing forecast ladder, use new boards and alpha 0.01 against both controls.",
        "runner": "colonist_rl.v9_research; stock production evaluator and market, no optional forecast tapes or altered timeouts",
        "result_scope": "Games focus one policy at a time on the three pinned fields; rotations are paired by board/physical seat.",
    }
    encoded = (json.dumps(record, indent=2, allow_nan=False) + "\n").encode()
    target = HERE / "protocol.json"
    assert not target.exists() or target.read_bytes() == encoded
    target.write_bytes(encoded)
    print(record["runtime"]["source"])


if __name__ == "__main__":
    main()
