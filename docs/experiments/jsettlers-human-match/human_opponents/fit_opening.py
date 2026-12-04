"""Refit the Division 1 opening policy and evaluate its predictions on the fixed split."""

from __future__ import annotations

import argparse
import gzip
import json
import runpy
from collections import Counter
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import numpy as np

from colonist_rl.board import BoardSpec, Port
from colonist_rl.contracts import RESOURCES
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner import human_opening as model
from colonist_rl.planner.human_opponent import HumanTournamentPolicy
from colonist_rl.simulator import corrected_game

HERE = Path(__file__).resolve().parent
EXPERIMENTS = HERE.parents[1]
ROOT = EXPERIMENTS.parents[1]
SOURCE = EXPERIMENTS / "tournament-replays-2026-12-02/data"
SPLIT = EXPERIMENTS / "trade-scorer-replay/tournament-spending/split.json"
WEIGHTS = ROOT / "src/colonist_rl/planner/human_opening_v1.json"
PENALTY = 2.0


@dataclass
class Decision:
    game: str
    phase: str
    matrix: np.ndarray
    label: int
    baseline: int | None
    incumbent: int | None
    deployed: int | None


def replay(facts, labels, *, evaluate, implant):
    env = corrected_game(cache_observations=True)
    env.reset(seed=0)
    coords = [(t.q, t.r) for t in env.board.tiles]
    faces = {
        (x, y): (resource.upper(), number) for x, y, resource, number in facts["board"]["tiles"]
    }
    land = [faces[2 * q + r, 3 * r] for q, r in coords]
    board = BoardSpec.from_hexes(coords, [r for r, _ in land], [n for _, n in land])
    ports = tuple(
        Port(
            (board.vertices.index(tuple(a)), board.vertices.index(tuple(b))),
            None if r == "generic" else r.upper(),
            3 if r == "generic" else 2,
        )
        for r, a, b in facts["board"]["ports"]
    )
    board = replace(board, ports=ports)
    implant(env, board)
    edges = {
        tuple(x + y for x, y in zip(board.vertices[a], board.vertices[b], strict=True)): i
        for i, (a, b) in enumerate(board.edges)
    }
    bots = [PlannerPolicy() for _ in range(4)] if evaluate else []
    candidates = [HumanTournamentPolicy() for _ in range(4)] if evaluate else []
    rows = []
    for pick in labels["opening"]["picks"]:
        seat = pick["seat"] - 1
        site = board.vertices.index(tuple(pick["vertex"]))
        for phase, target, count in (
            (model.SETTLE, site, pick["legal_settlements"]),
            (model.ROAD, edges[tuple(pick["road"])], pick["legal_roads"]),
        ):
            view = env.observe()
            assert view.context.kind == phase and view.player_id == seat
            assert len(view.legal_actions) == count
            targets = [a.target for a in view.legal_actions]
            label = targets.index(target)
            matrix = model.opening_features(view)
            assert matrix is not None and matrix.shape == (count, len(model.FEATURES[phase]))
            baseline = view.legal_actions.index(bots[seat].act(view)) if evaluate else None
            incumbent = deployed = None
            if evaluate:
                with patch(
                    "colonist_rl.planner.human_opponent.choose_opening", wraps=model.choose_opening
                ) as choose:
                    deployed = view.legal_actions.index(candidates[seat].act(view))
                assert choose.call_count == 1 and choose.call_args.args[0] is view
                incumbent = view.legal_actions.index(choose.call_args.args[1])
            rows.append(Decision(facts["id"], phase, matrix, label, baseline, incumbent, deployed))
            env.step(view.legal_actions[label])
    assert len(rows) == 16
    grants = {
        e[1] - 1: Counter(r.upper() for r in e[2:])
        for e in facts["events"][: next(i for i, e in enumerate(facts["events"]) if e[0] == "roll")]
        if e[0] == "production_or_grant"
    }
    assert all(env.observe(s).hand == tuple(grants[s][r] for r in RESOURCES) for s in range(4))
    return rows


def fit(rows):
    # Scale by training-menu variation only. A shared utility offset cancels in softmax.
    scale = np.concatenate([r.matrix - r.matrix.mean(axis=0) for r in rows]).std(axis=0)
    scale[scale < 1e-8] = 1
    grouped = {}
    for size in sorted({len(r.matrix) for r in rows}):
        subset = [r for r in rows if len(r.matrix) == size]
        grouped[size] = (np.stack([r.matrix / scale for r in subset]), [r.label for r in subset])

    def objective(w, derivatives=True):
        loss = PENALTY * (w @ w) / 2
        gradient = PENALTY * w
        hessian = PENALTY * np.eye(len(w))
        for x, y in grouped.values():
            scores = x @ w
            scores -= scores.max(axis=1, keepdims=True)
            exp = np.exp(scores)
            sums = exp.sum(axis=1)
            actual = np.arange(len(y)), y
            loss += (np.log(sums) - scores[actual]).sum()
            if derivatives:
                p = exp / sums[:, None]
                mu = np.einsum("ij,ijk->ik", p, x)
                centered = x - mu[:, None, :]
                gradient += (mu - x[actual]).sum(axis=0)
                hessian += np.einsum("ij,ijk,ijl->kl", p, centered, centered, optimize=True)
        return loss, gradient, hessian

    w = np.zeros(len(scale))
    for _ in range(60):
        loss, gradient, hessian = objective(w)
        if np.abs(gradient).max() < 1e-6:
            break
        delta = np.linalg.solve(hessian, gradient)
        step = 1.0
        while objective(w - step * delta, False)[0] > loss + 1e-11:
            step /= 2
            if step < 1e-10:
                raise RuntimeError("opening fit line search failed")
        w -= step * delta
    assert np.abs(objective(w)[1]).max() < 1e-6
    return w / scale


def summarize(rows, weights):
    records = []
    for r in rows:
        scores = r.matrix @ weights
        best = np.flatnonzero(scores == scores.max())
        selected = r.incumbent if r.incumbent in best else int(best[0])
        assert selected == r.deployed, (r.game, r.phase, selected, r.deployed)
        records.append(
            {
                "id": r.game,
                "top1": int(r.deployed == r.label),
                "baseline": int(r.baseline == r.label),
                "expected_rank": float(
                    1
                    + (scores > scores[r.label]).sum()
                    + 0.5 * ((scores == scores[r.label]).sum() - 1)
                ),
                "log_loss": float(
                    np.log(np.exp(scores - scores.max()).sum()) - scores[r.label] + scores.max()
                ),
            }
        )
    games = sorted({r.game for r in rows})

    def by_board(field):
        return np.array([np.mean([r[field] for r in records if r["id"] == g]) for g in games])

    delta = by_board("top1") - by_board("baseline")
    draws = np.random.default_rng(31475).choice(delta, (20000, len(delta))).mean(axis=1)
    return {
        "decisions": len(records),
        "boards": len(games),
        "correct": sum(r["top1"] for r in records),
        "v8_correct": sum(r["baseline"] for r in records),
        "mean_human_rank": float(by_board("expected_rank").mean()),
        "log_loss": float(by_board("log_loss").mean()),
        "uniform_log_loss": float(np.mean([np.log(len(r.matrix)) for r in rows])),
        "top1_minus_v8_game_bootstrap_95": np.quantile(draws, [0.025, 0.975]).tolist(),
    }


def main(*, verify_only):
    split = json.loads(SPLIT.read_text())
    train, test = set(split["development"]), set(split["evaluation"])
    assert len(train) == 70 and len(test) == 35 and not train & test
    archive = SOURCE / "champs-s35-d1.jsonl.gz"
    assert sha256(archive.read_bytes()).hexdigest() == split["source_sha256"]
    with gzip.open(archive, "rt") as stream:
        next(stream)
        facts = {g["id"]: g for g in map(json.loads, stream)}
    with gzip.open(SOURCE / "champs-s35-d1-openings.jsonl.gz", "rt") as stream:
        labels = {g["id"]: g for g in map(json.loads, stream)}
    assert set(facts) == set(labels) == train | test
    implant = runpy.run_path(
        str(EXPERIMENTS / "competitive-opening-2026-12-02/replay-fork/replay.py")
    )["implant"]
    split_digest = sha256(SPLIT.read_bytes()).hexdigest()
    if verify_only:
        artifact = json.loads(WEIGHTS.read_bytes())
        assert (
            artifact["source_sha256"] == split["source_sha256"]
            and artifact["split_sha256"] == split_digest
        )
        coefficients = artifact["coefficients"]
    else:
        training = [
            row
            for gid in sorted(train)
            for row in replay(facts[gid], labels[gid], evaluate=False, implant=implant)
        ]
        assert len(training) == 16 * len(train)
        coefficients = {
            phase: fit([r for r in training if r.phase == phase]).tolist()
            for phase in model.FEATURES
        }
        artifact = {
            "version": "twosheep-champs-s35-d1-opening-v1",
            "source_sha256": split["source_sha256"],
            "split_sha256": split_digest,
            "training_games": len(train),
            "l2": PENALTY,
            "features": model.FEATURES,
            "coefficients": coefficients,
        }
        WEIGHTS.write_text(json.dumps(artifact, indent=2) + "\n")
    model._weights.cache_clear()
    evaluation = [
        row
        for gid in sorted(test)
        for row in replay(facts[gid], labels[gid], evaluate=True, implant=implant)
    ]
    outcomes = {
        phase: summarize([r for r in evaluation if r.phase == phase], coefficients[phase])
        for phase in model.FEATURES
    }
    (HERE / "opening-results.json").write_text(
        json.dumps(
            {
                "development_decisions": 16 * len(train),
                "deployed_policy_predictions_verified": len(evaluation),
                "evaluation": outcomes,
                "development_games": sorted(train),
                "evaluation_games": sorted(test),
            },
            indent=2,
        )
        + "\n"
    )
    print(json.dumps(outcomes, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify-only", action="store_true", help="Use the packaged opening weights"
    )
    main(verify_only=parser.parse_args().verify_only)
