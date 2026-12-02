"""Train on paired action differences and evaluate exact-menu choices on held-out boards."""

from __future__ import annotations

import hashlib
import json
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter_ns

import numpy as np

from .adapters.observation_io import view_from_dict
from .contracts import Observation
from .public_turn_planner import _initial_projection
from .race_action_effects import _TARGETS, BUY, END, TRADE, board_jobs, model_inputs, rank_metrics
from .race_ssl import (
    NONE,
    ForecastRow,
    _covers,
    _fundable_one_trade,
    _geometry_recipes,
    _per_roll,
    _project_root,
    _ratios,
    analytic_forecast,
)

_PENALTY = 5.0
_UTILITY = np.array((1.0, 0.0, -0.5, -1.0))
_METHODS = ("ridge", "analytic", "public_probe", "always_end", "action_prior")
_PROBE_RNG = random.Random(169030)
_PROBE_DICE = tuple(
    tuple(_PROBE_RNG.randint(1, 6) + _PROBE_RNG.randint(1, 6) for _ in range(4)) for _ in range(8)
)


@dataclass(frozen=True)
class Ridge:
    mean: np.ndarray
    scale: np.ndarray
    intercept: np.ndarray
    weights: np.ndarray

    def predict(self, row):
        return np.clip(self.intercept + ((row - self.mean) / self.scale) @ self.weights, -1, 1)


def paired_differences(outcomes) -> np.ndarray:
    observations = np.asarray(
        [[tuple(o[field] for field in _TARGETS) for o in replicate] for replicate in outcomes],
        dtype=np.float64,
    )
    return (observations[:, 1:] - observations[:, :1]).mean(axis=0)


def fit_ridge(features, targets, kinds, weights) -> dict[str, Ridge]:
    result = {}
    kinds = np.asarray(kinds)
    for kind in (TRADE, BUY):
        mask = kinds == kind
        if not mask.any():
            raise ValueError(f"no paired training observations for {kind}")
        x, y, w = features[mask], targets[mask], weights[mask]
        w = w / w.mean()
        mean = np.average(x, axis=0, weights=w)
        scale = np.sqrt(np.average((x - mean) ** 2, axis=0, weights=w))
        scale[scale < 1e-12] = 1.0
        intercept = np.average(y, axis=0, weights=w)
        x = (x - mean) / scale
        coefficients = np.linalg.solve(
            x.T @ (x * w[:, None]) + _PENALTY * np.eye(x.shape[1]), x.T @ (y * w[:, None])
        )
        result[kind] = Ridge(mean, scale, intercept, coefficients)
    return result


@dataclass(frozen=True)
class Case:
    board: int
    view: Observation
    indices: tuple[int, ...]
    outcomes: list

    @property
    def kinds(self) -> tuple[str, ...]:
        return tuple(self.view.legal_actions[i].kind for i in self.indices)

    @property
    def labels(self) -> np.ndarray:
        return np.vstack((np.zeros(len(_TARGETS)), paired_differences(self.outcomes)))


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_cases(out: Path, capture: dict, role: str) -> tuple[Case, ...]:
    results = []
    for board in capture["boards"]:
        path = out / board["path"]
        if path.parent.name != role:
            continue
        if _digest(path) != board["sha256"]:
            raise ValueError(f"capture board digest mismatch for {path}")
        packet = json.loads(path.read_bytes())
        if (
            (role, packet["board"], packet["seat"]) not in board_jobs()
            or path.stem != str(packet["board"])
            or board["cases"] != len(packet["cases"])
        ):
            raise ValueError("captured board does not match its registered cohort")
        versions = set()
        for record in packet["cases"]:
            view = view_from_dict(record["observation"])
            case = Case(packet["board"], view, tuple(record["indices"]), record["outcomes"])
            if (
                case.kinds[0] != END
                or len(set(case.kinds)) != len(case.kinds)
                or any(k not in (TRADE, BUY) for k in case.kinds[1:])
                or len(record["seeds"]) != capture["replicates"]
                or len(case.outcomes) != capture["replicates"]
                or any(len(draw) != len(case.indices) for draw in case.outcomes)
                or view.player_id != packet["seat"]
                or view.bank is not None
                or view.beliefs
                or view.context.version in versions
            ):
                raise ValueError("paired case does not match its registered menu or replicates")
            versions.add(view.context.version)
            results.append(case)
    return tuple(results)


def _fit_cases(cases):
    features = np.concatenate([model_inputs(c.view, c.indices) for c in cases])
    targets = np.concatenate([c.labels[1:] for c in cases])
    keys = [(c.board, kind) for c in cases for kind in c.kinds[1:]]
    coverage = Counter(keys)
    weights = np.array([1 / coverage[key] for key in keys])
    return fit_ridge(features, targets, tuple(kind for _, kind in keys), weights)


def _analytic(view, indices):
    forecasts = [analytic_forecast(ForecastRow(view, i, None)) for i in indices]
    scores = np.asarray(
        [(1 - f.opportunity[NONE], 0.0, f.rival_point, f.rival_win) for f in forecasts]
    )
    return scores - scores[:1]


def _point_ready(hand, recipes, ratios, bank=None) -> bool:
    for cost in recipes:
        if _covers(hand, cost):
            return True
        if _fundable_one_trade(hand, cost, ratios) and (
            bank is None or all(n >= h or b > 0 for h, n, b in zip(cost, hand, bank, strict=True))
        ):
            return True
    return False


def _public_probe(view, indices, *, centered=True):
    """Eight shared public production futures with a bounded point-build search."""
    recipes = _geometry_recipes(view, view.player_id)
    ratios = _ratios(view)
    stock = _initial_projection(view).bank_lower
    per_roll = _per_roll(view, view.player_id)
    gains = tuple(
        tuple(sum(per_roll[roll - 2][i] for roll in path) for i in range(5)) for path in _PROBE_DICE
    )
    prior = view.rules.development_cards[-1] / sum(view.rules.development_cards)
    scores = []
    for index in indices:
        action = view.legal_actions[index]
        after = _project_root(view, action).hand
        following_stock = tuple(b + h - a for b, h, a in zip(stock, view.hand, after, strict=True))
        if action.kind != END and _point_ready(after, recipes, ratios, following_stock):
            chance = 1.0
        else:
            chance = sum(
                _point_ready(
                    tuple(a + g for a, g in zip(after, delta, strict=True)), recipes, ratios
                )
                for delta in gains
            ) / len(gains)
            if action.kind == BUY:
                chance += prior * (1 - chance)
        scores.append((chance, 0.0, 0.0, 0.0))
    estimates = np.asarray(scores)
    return estimates - estimates[:1] if centered else estimates


def _evaluate_case(case: Case, models: dict[str, Ridge]):
    size = len(case.indices)
    zeros = np.zeros((size, len(_TARGETS)))
    view, indices, kinds = case.view, case.indices, case.kinds
    start = perf_counter_ns()
    learned = zeros.copy()
    learned[1:] = [
        models[kind].predict(x) for kind, x in zip(kinds[1:], model_inputs(view, indices))
    ]
    ridge_ns = perf_counter_ns() - start
    start = perf_counter_ns()
    probe = _public_probe(view, indices)
    probe_ns = perf_counter_ns() - start
    references = {
        "ridge": learned,
        "analytic": _analytic(view, indices),
        "public_probe": probe,
        "always_end": zeros,
        "action_prior": np.vstack((zeros[0], *(models[k].intercept for k in kinds[1:]))),
    }
    return references, {"ridge": ridge_ns / 1_000, "public_probe": probe_ns / 1_000}


def _regret_gain(boards, reference: str) -> dict:
    gains = np.asarray(
        [
            np.mean(
                [c[reference]["utility"]["regret"] - c["ridge"]["utility"]["regret"] for c in cases]
            )
            for cases in boards.values()
        ]
    )
    rng = np.random.default_rng(169030)
    draws = rng.choice(gains, size=(4_000, len(gains)), replace=True).mean(axis=1)
    return {
        "mean": float(gains.mean()),
        "board_bootstrap_95": np.quantile(draws, (0.025, 0.975)).tolist(),
        "boards_gain_tie_loss": [
            int(np.count_nonzero(gains > 1e-12)),
            int(np.count_nonzero(abs(gains) <= 1e-12)),
            int(np.count_nonzero(gains < -1e-12)),
        ],
    }


def _coverage(cases):
    coverage: Counter = Counter()
    by_kind: dict[str, Counter] = defaultdict(Counter)
    draws: Counter = Counter()
    for case in cases:
        for i, kind in enumerate(case.kinds):
            by_kind[kind]["roots"] += 1
            if kind == BUY:
                seen = {replicate[i]["draw"] for replicate in case.outcomes}
                if len(seen) != 1 or None in seen:
                    raise ValueError("BUY did not preserve the identical unknown pre-root deck")
                draws.update(seen)
            for replicate in case.outcomes:
                row = replicate[i]
                by_kind[kind]["branches"] += 1
                by_kind[kind]["steps"] += row["steps"]
                for field in (
                    *_TARGETS,
                    "next_turn_reached",
                    "completed_next_turn",
                    "matching_play",
                    "own_win",
                ):
                    by_kind[kind][field] += row[field]
        coverage["cases"] += 1
        coverage["three_candidates"] += len(case.kinds) == 3
    return {
        **coverage,
        "boards": len({c.board for c in cases}),
        "candidate_kinds": dict(by_kind),
        "root_buy_draws": dict(draws),
    }


def _write_json(path: Path, data) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, allow_nan=False, indent=2, sort_keys=True) + "\n")
    temp.replace(path)


def fit_study(out: Path) -> dict:
    capture_path = out / "capture-summary.json"
    capture = json.loads(capture_path.read_bytes())
    if capture["schema_version"] != 1 or tuple(map(tuple, capture["jobs"])) != board_jobs():
        raise ValueError("fit requires the complete registered TRAIN and holdout capture")
    if len(capture["boards"]) != len(board_jobs()) or {
        row["path"] for row in capture["boards"]
    } != {f"{role}/{board}.json" for role, board, _ in board_jobs()}:
        raise ValueError("capture does not cover each registered board exactly once")
    if _digest(out / "capture-manifest.json") != capture["capture_manifest_sha256"]:
        raise ValueError("capture manifest digest mismatch")

    train = _load_cases(out, capture, "train")
    models = _fit_cases(train)
    weights_path = out / "ridge-model.json"
    _write_json(
        weights_path,
        {
            kind: {
                field: getattr(model, field).tolist()
                for field in ("mean", "scale", "intercept", "weights")
            }
            for kind, model in models.items()
        },
    )

    holdout = _load_cases(out, capture, "holdout")
    boards: dict[int, list[dict]] = defaultdict(list)
    timings: dict[str, list[float]] = defaultdict(list)
    direction: dict[tuple, list[dict]] = defaultdict(list)
    predictions = []
    for case in holdout:
        outcome = case.labels
        estimates, elapsed = _evaluate_case(case, models)
        sample = {}
        for method, predicted in estimates.items():
            sample[method] = {
                "utility": rank_metrics(tuple(outcome @ _UTILITY), tuple(predicted @ _UTILITY)),
                **{
                    key: rank_metrics(tuple(outcome[:, i]), tuple(predicted[:, i]))
                    for i, key in enumerate(_TARGETS)
                },
            }
            for j, kind in enumerate(case.kinds[1:], 1):
                for i, key in enumerate((*_TARGETS, "utility")):
                    actual, score = (
                        (outcome[j, i], predicted[j, i])
                        if key != "utility"
                        else (outcome[j] @ _UTILITY, predicted[j] @ _UTILITY)
                    )
                    direction[method, kind, key].append(rank_metrics((0.0, actual), (0.0, score)))
        boards[case.board].append(sample)
        for method, us in elapsed.items():
            timings[method].append(us)
        predictions.append(
            {
                "board": case.board,
                "version": case.view.context.version,
                "indices": case.indices,
                "kinds": case.kinds,
                "observed_delta": outcome.tolist(),
                "estimated_delta": {
                    method: estimate.tolist() for method, estimate in estimates.items()
                },
            }
        )

    def readout(rows):
        comparisons = sum(row["ordered_pairs"] for row in rows)
        correct = sum(row["pair_credit"] for row in rows)
        return {
            "pairs": comparisons,
            "pair_credit": correct,
            "agreement": correct / comparisons if comparisons else None,
        }

    methods = {}
    for method in _METHODS:
        method_rows = [c[method] for cases in boards.values() for c in cases]
        methods[method] = {
            "utility_regret": float(
                np.mean(
                    [
                        np.mean([c[method]["utility"]["regret"] for c in cases])
                        for cases in boards.values()
                    ]
                )
            ),
            "selections": dict(
                Counter(
                    p["kinds"][c["utility"]["selected"]]
                    for p, c in zip(predictions, method_rows, strict=True)
                )
            ),
            "rank": {
                target: readout([row[target] for row in method_rows])
                for target in (*_TARGETS, "utility")
            },
            "direction_vs_end": {
                kind: {key: readout(direction[method, kind, key]) for key in (*_TARGETS, "utility")}
                for kind in (TRADE, BUY)
            },
        }
    regret = {method: _regret_gain(boards, method) for method in _METHODS if method != "ridge"}
    report = {
        "schema_version": 1,
        "capture_summary_sha256": _digest(capture_path),
        "fitted_source_sha256": _digest(Path(__file__)),
        "ridge_weights_sha256": _digest(weights_path),
        "ridge_penalty": _PENALTY,
        "utility_target_order": _TARGETS,
        "utility_weights": _UTILITY.tolist(),
        "train_coverage": _coverage(train),
        "holdout_coverage": _coverage(holdout),
        "methods": methods,
        "ridge_regret_gain": regret,
        "advance": all(comparison["board_bootstrap_95"][0] > 0 for comparison in regret.values()),
        "holdout_cost_us": {
            method: {"p50": float(np.median(values)), "p95": float(np.quantile(values, 0.95))}
            for method, values in timings.items()
        },
        "replicates": capture["replicates"],
        "probe_paths": len(_PROBE_DICE),
    }
    _write_json(out / "holdout-choices.json", predictions)
    _write_json(out / "fit-summary.json", report)
    print(
        f"evaluated {len(holdout)} holdout roots on {len(boards)} boards, "
        f"advance={report['advance']}"
    )
    return report
