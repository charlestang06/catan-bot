"""Compare raw with a fixed recipe selector at one or both setup settlements."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from statistics import mean

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.opening_position_value import opening_slate, setup_stage
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.simulator import corrected_game
from tools.opening_position_value_study import _play, _source_binding
from tools.turn_win_study import _action, _driver, _write

BOARDS = tuple(range(169180200, 169180212))
STAGES = {"raw": (), "first_only": (1,), "both": (1, 2)}
TRAIN_DIAGNOSTICS = Path(
    "/private/tmp/ctn-opening-placement/runs/opening-strategy-wave/placement/train-diagnostics.json"
)
TRAIN_SHA256 = "afc80587be324362082890ad5c547d35f0d67cbe691af5d065cdb5718e99e2e2"
ROOT = Path(__file__).resolve().parents[1]


class PlacementActor:
    def __init__(self, stages):
        self.stages = stages
        self.raw = PublicTurnPlannerPolicy()
        self.picks = []

    def act(self, view):
        incumbent = _action(view, self.raw.act(view))
        stage = setup_stage(view)
        if stage is None:
            return incumbent
        slate = opening_slate(view, incumbent)
        selected = (
            max(slate, key=lambda c: c.recipe_score).action if stage in self.stages else incumbent
        )
        self.picks.append(
            {
                "stage": stage,
                "version": view.context.version,
                "incumbent": asdict(incumbent),
                "selected": asdict(_action(view, selected)),
                "recipe_slate": [
                    {"action": asdict(c.action), "score": c.recipe_score} for c in slate
                ],
                "visible_state": observation_to_dict(replace(view, bank=None, beliefs=())),
            }
        )
        return selected


def _pair(job):
    seed, seat = job
    games = {}
    for arm, stages in STAGES.items():
        actor = PlacementActor(stages)
        game = _play(_driver(seed, seat), actor)
        if tuple(p["stage"] for p in actor.picks) != (1, 2):
            raise ValueError("expected two legal setup settlements")
        for pick in actor.picks:
            if pick["stage"] not in stages and pick["selected"] != pick["incumbent"]:
                raise ValueError("an excluded stage displaced the raw action")
        games[arm] = {**game, "choices": actor.picks}
    raw, first, both = (games[k] for k in STAGES)
    if (
        len({json.dumps(g["choices"][0]["visible_state"], sort_keys=True) for g in games.values()})
        != 1
    ):
        raise ValueError("the first placement must come from a shared exact state")
    if first["choices"][0] != both["choices"][0]:
        raise ValueError("recipe arms must choose the same first settlement")
    a, b = first["choices"][1], both["choices"][1]
    if (a["visible_state"], a["incumbent"]) != (b["visible_state"], b["incumbent"]):
        raise ValueError("recipe arms must compare second settlements on the same menu")
    for candidate, control, stages in ((first, raw, (1,)), (both, first, (2,))):
        if all(
            candidate["choices"][i - 1]["selected"] == control["choices"][i - 1]["selected"]
            for i in stages
        ) and any(candidate[k] != control[k] for k in ("winner", "steps", "focal_vp")):
            raise ValueError("arms diverged despite using the same placement actions")
    return {"board": seed, "seat": seat, "games": games}


def _contrast(values):
    rng = np.random.default_rng(169180200)
    draws = rng.choice(values, size=(8_000, len(values))).mean(axis=1)
    return {
        "difference": mean(values),
        "board_bootstrap_95": np.quantile(draws, (0.025, 0.975)).tolist(),
        "board_differences": values,
    }


def summarize(pairs):
    indexed = {(p["board"], p["seat"]): p["games"] for p in pairs}
    expected = {(b, s) for b in BOARDS for s in range(4)}
    if len(pairs) != len(expected) or set(indexed) != expected:
        raise ValueError("expected one complete matched panel")
    arms, contrasts = {}, {}
    for arm in STAGES:
        games = [row[arm] for row in indexed.values()]
        choices = Counter(
            p["stage"] for game in games for p in game["choices"] if p["selected"] != p["incumbent"]
        )
        arms[arm] = {
            "games": len(games),
            "wins": sum(g["won"] for g in games),
            "mean_final_vp": mean(g["focal_vp"] for g in games),
            "changes_by_stage": [choices[i] for i in (1, 2)],
        }
    for treatment, control in (("first_only", "raw"), ("both", "raw"), ("both", "first_only")):
        differences = {}
        for endpoint in ("won", "focal_vp"):
            differences[endpoint] = [
                [
                    int(indexed[b, s][treatment][endpoint]) - int(indexed[b, s][control][endpoint])
                    for s in range(4)
                ]
                for b in BOARDS
            ]
        flips = {"gain": [], "loss": []}
        for board, deltas in zip(BOARDS, differences["won"], strict=True):
            for seat, delta in enumerate(deltas):
                if delta:
                    flips["gain" if delta > 0 else "loss"].append([board, seat])
        contrasts[f"{treatment}_minus_{control}"] = {
            "flips": flips,
            **{name: _contrast([mean(b) for b in deltas]) for name, deltas in differences.items()},
        }
    return {"boards": BOARDS, "arms": arms, "contrasts": contrasts}


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sources():
    return {**_source_binding(), str(Path(__file__).relative_to(ROOT)): _digest(Path(__file__))}


def run(out, workers, diagnostics):
    if _digest(diagnostics) != TRAIN_SHA256:
        raise ValueError("the declared TRAIN diagnostic bytes changed")
    out.mkdir(parents=True, exist_ok=False)
    (out / "train-diagnostics.json").write_bytes(diagnostics.read_bytes())
    sources = _sources()
    _write(
        out / "protocol.json",
        {
            "board_seeds": BOARDS,
            "focal_seats": (0, 1, 2, 3),
            "arms": STAGES,
            "workers": workers,
            "lineup": ("heuristic",) * 3,
            "no_domestic_offers": True,
            "backend": corrected_game().backend_version,
            "topology_sha256": topology_shim_sha256(),
            "source_commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "source_sha256": sources,
            "train_diagnostics_sha256": TRAIN_SHA256,
        },
    )
    pairs, packets = [], {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for pair in pool.map(_pair, ((b, s) for b in BOARDS for s in range(4))):
            name = f"{pair['board']}-{pair['seat']}.json"
            _write(out / name, pair)
            packets[name] = _digest(out / name)
            pairs.append(pair)
            if len(pairs) % 4 == 0:
                print(f"{len(pairs) // 4}/{len(BOARDS)} finished boards", flush=True)
    if sources != _sources():
        raise ValueError("study source changed during the evaluation")
    _write(out / "result.json", {**summarize(pairs), "packet_sha256": packets})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/opening-strategy-wave/first-pick"))
    parser.add_argument("--train-diagnostics", type=Path, default=TRAIN_DIAGNOSTICS)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    run(args.out, args.workers, args.train_diagnostics)


if __name__ == "__main__":
    main()
