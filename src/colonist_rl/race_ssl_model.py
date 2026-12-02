"""Train public forecasts using the existing policy graph and recurrent backbone."""

from __future__ import annotations

import hashlib
import json
import math
import random
import time
from collections import defaultdict
from dataclasses import asdict, replace
from pathlib import Path
from statistics import mean

import torch
from torch import nn
from torch.nn import functional as F

from .contracts import RESOURCES
from .policy import ACTION_DIM, KINDS
from .race_ssl import ForecastProbabilities, ForecastTargets, analytic_forecast
from .race_ssl_capture import (
    DEV_BOARDS,
    PARENT_SHA256,
    TRAIN_BOARDS,
    load_frozen_parent,
    read_episode,
)

_BACKBONE = ("node_in.", "self_layers.", "neighbor_layers.", "state_in.", "gru.")
_HEADS = ("point_opportunity", "site_open", "rival_point", "rival_win")
_SEED = 20261202


def _is_backbone(key):
    return key.startswith(_BACKBONE)


def _write_tensor_file(path: Path, value) -> None:
    temp = path.with_suffix(".tmp")
    torch.save(value, temp)
    temp.replace(path)


def save_pretrained_backbone(policy, path: Path, metadata=None) -> None:
    state = {
        key: value.detach().cpu() for key, value in policy.state_dict().items() if _is_backbone(key)
    }
    _write_tensor_file(
        Path(path),
        {
            "format": "colonist-rl.race-ssl-backbone",
            "version": 1,
            "hidden_size": policy.hidden_size,
            "weights": state,
            "metadata": metadata or {},
        },
    )


def load_pretrained_backbone(policy, path: str | Path) -> None:
    """Replace the graph, state and GRU weights while preserving policy heads."""
    data = torch.load(path, map_location="cpu", weights_only=True)
    if (
        data.get("format") != "colonist-rl.race-ssl-backbone"
        or data.get("version") != 1
        or data.get("hidden_size") != policy.hidden_size
    ):
        raise ValueError("incompatible SSL backbone")
    weights = data["weights"]
    state = policy.state_dict()
    declared = {key for key in state if _is_backbone(key)}
    if set(weights) != declared or any(
        not isinstance(value, torch.Tensor)
        or value.shape != state[key].shape
        or value.dtype != state[key].dtype
        or not bool(torch.isfinite(value).all())
        for key, value in weights.items()
    ):
        raise ValueError("invalid SSL backbone weights")
    policy.load_state_dict(state | weights, strict=True)


class ForecastModel(nn.Module):
    def __init__(self, policy):
        super().__init__()
        self.policy = policy
        for name, parameter in self.policy.named_parameters():
            parameter.requires_grad_(_is_backbone(name))
        size = policy.hidden_size
        self.action = nn.Linear(ACTION_DIM, size)
        self.forecast = nn.Sequential(nn.Linear(3 * size, size), nn.Tanh(), nn.Linear(size, 6))

    def predict_many(self, rows, memories, selected=None):
        """Advance all chronological memories and score only requested rows."""
        if selected is None:
            selected = tuple(range(len(rows)))
        encoded = self.policy._recurrent_many(tuple(r.view for r in rows), tuple(memories))
        memory = tuple(hidden for _, _, hidden in encoded)
        if not selected:
            return self.action.weight.new_empty((0, 6)), memory
        actions, states, sites, node_actions = [], [], [], []
        for index in selected:
            row = rows[index]
            a = row.action
            nodes, (vertex_offset, edge_offset, player_nodes), state = encoded[index]
            raw = [0.0] * ACTION_DIM
            raw[KINDS.index(a.kind)] = 1.0
            base = len(KINDS)
            raw[base : base + 5] = [value / 4 for value in a.give]
            raw[base + 5 : base + 10] = [value / 4 for value in a.receive]
            if a.resource in RESOURCES:
                raw[base + 10 + RESOURCES.index(a.resource)] = 1.0
            if a.second_resource in RESOURCES:
                raw[base + 15 + RESOURCES.index(a.second_resource)] = 1.0
            target = state.new_zeros(state.shape)
            if a.target is not None:
                if a.kind in ("BUILD_ROAD", "PLAY_ROAD_BUILDING"):
                    target = nodes[edge_offset + a.target]
                elif a.kind == "MOVE_ROBBER":
                    target = nodes[a.target]
                else:
                    target = nodes[vertex_offset + a.target]
            if a.partner in player_nodes:
                target = target + nodes[player_nodes[a.partner]]
            actions.append(raw)
            node_actions.append(target)
            states.append(state)
            sites.append(
                state.new_zeros(state.shape)
                if row.site is None
                else nodes[vertex_offset + row.site]
            )
        action_features = torch.tanh(
            self.action(self.action.weight.new_tensor(actions)) + torch.stack(node_actions)
        )
        return self.forecast(
            torch.cat((torch.stack(states), action_features, torch.stack(sites)), dim=1)
        ), memory


def _supervised_counts(batch):
    return {
        head: sum(
            getattr(row.targets, head) is not None
            for episode in batch
            for row in episode.rows
            if row.targets is not None
        )
        for head in _HEADS
    }


def _chunk_loss(logits, targets, counts):
    losses = []
    for column, head in enumerate(_HEADS):
        valid = [
            (i, getattr(t, head)) for i, t in enumerate(targets) if getattr(t, head) is not None
        ]
        if not valid:
            continue
        indices, labels = zip(*valid, strict=True)
        if column == 0:
            loss = F.cross_entropy(
                logits[list(indices), :3],
                torch.tensor(labels, device=logits.device),
                reduction="sum",
            )
        else:
            values = logits[list(indices), column + 2]
            loss = F.binary_cross_entropy_with_logits(
                values, values.new_tensor(labels), reduction="sum"
            )
        losses.append(loss / counts[head])
    return sum(losses) / sum(bool(count) for count in counts.values())


def fit_forecast(
    model: ForecastModel,
    episodes,
    *,
    epochs: int = 4,
    batch_size: int = 8,
    chunk_size: int = 16,
) -> list[float]:
    """Backpropagate through 16 own decisions. Update after a full episode batch."""
    if not episodes or min(epochs, batch_size, chunk_size) < 1:
        raise ValueError("forecast fitting requires episodes and positive budgets")
    model.train()
    optimizer = torch.optim.Adam(
        (parameter for parameter in model.parameters() if parameter.requires_grad), lr=3e-4
    )
    rng = random.Random(_SEED)
    updates = []
    for epoch in range(epochs):
        order = list(episodes)
        rng.shuffle(order)
        for start in range(0, len(order), batch_size):
            batch = order[start : start + batch_size]
            counts = _supervised_counts(batch)
            if not any(counts.values()):
                continue
            optimizer.zero_grad(set_to_none=True)
            memories = [None] * len(batch)
            max_length = max(len(ep.rows) for ep in batch)
            update_loss = 0.0
            for chunk in range(0, max_length, chunk_size):
                chunk_values, chunk_targets = [], []
                for t in range(chunk, min(chunk + chunk_size, max_length)):
                    active = tuple(i for i, ep in enumerate(batch) if t < len(ep.rows))
                    rows = tuple(batch[i].rows[t] for i in active)
                    selected = tuple(
                        i
                        for i, row in enumerate(rows)
                        if row.targets is not None
                        and any(getattr(row.targets, head) is not None for head in _HEADS)
                    )
                    logits, hidden = model.predict_many(
                        rows, tuple(memories[i] for i in active), selected
                    )
                    for i, h in zip(active, hidden, strict=True):
                        memories[i] = h
                    if selected:
                        chunk_values.append(logits)
                        chunk_targets.extend(rows[i].targets for i in selected)
                if chunk_targets:
                    loss = _chunk_loss(torch.cat(chunk_values), chunk_targets, counts)
                    if not bool(torch.isfinite(loss)):
                        raise ValueError("nonfinite SSL loss")
                    loss.backward()
                    update_loss += float(loss.detach())
                memories = [h.detach() if h is not None else None for h in memories]
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
            optimizer.step()
            updates.append(update_loss)
        print(f"SSL epoch {epoch + 1}/{epochs}, {len(updates)} updates", flush=True)
    return updates


def _probabilities(logits, row) -> ForecastProbabilities:
    opportunity = tuple(logits[:3].softmax(dim=0).tolist())
    site, point, win = logits[3:].sigmoid().tolist()
    return ForecastProbabilities(opportunity, None if row.site is None else site, point, win)


def _probability_fields(forecast):
    return forecast.opportunity, forecast.site_open, forecast.rival_point, forecast.rival_win


class _Calibration:
    def __init__(self):
        self.errors = defaultdict(list)
        self.bins = defaultdict(list)

    def observe(self, board, model, forecast, targets):
        for head, prob in zip(_HEADS, _probability_fields(forecast), strict=True):
            actual = getattr(targets, head)
            if actual is None:
                continue
            if head == "point_opportunity":
                error = sum((p - int(i == actual)) ** 2 for i, p in enumerate(prob))
                likelihood = prob[actual]
                for name, i in (("none", 0), ("direct", 1), ("bank", 2)):
                    self.bins[model, f"{head}_{name}"].append((prob[i], int(i == actual)))
            else:
                error = (prob - actual) ** 2
                likelihood = prob if actual else 1 - prob
                self.bins[model, head].append((prob, int(actual)))
            self.errors[model, head, board].append((error, -math.log(max(1e-8, likelihood))))

    def report(self):
        report = {}
        for model, head in sorted({(model, head) for model, head, _ in self.errors}):
            boards = sorted(
                (board, records)
                for (method, target, board), records in self.errors.items()
                if (method, target) == (model, head)
            )
            report.setdefault(model, {})[head] = {
                "rows": sum(len(records) for _, records in boards),
                "boards": len(boards),
                "brier": mean(mean(row[0] for row in records) for _, records in boards),
                "log_loss": mean(mean(row[1] for row in records) for _, records in boards),
            }
        for (model, name), values in sorted(self.bins.items()):
            bins = [[] for _ in range(5)]
            for probability, actual in values:
                bins[min(4, int(probability * 5))].append((probability, actual))
            report.setdefault(model, {}).setdefault("reliability", {})[name] = [
                {
                    "count": len(rows),
                    "mean_predicted": mean(row[0] for row in rows),
                    "observed_rate": mean(row[1] for row in rows),
                }
                if rows
                else {"count": 0}
                for rows in bins
            ]
        return report


@torch.inference_mode()
def evaluate_forecast(model: ForecastModel, episodes) -> tuple[dict, dict]:
    model.eval()
    factual, branches = _Calibration(), _Calibration()
    audit_cases = []
    # Retain chronological exact recurrence and compare both forecasts on all same rows.
    for episode in episodes:
        memory = None
        audits = {audit["version"]: audit for audit in episode.audit}
        for row in episode.rows:
            version = row.view.context.version
            analyze = row.targets is not None
            audit = audits.get(version)
            candidates = (
                tuple(replace(row, action_index=r["action_index"]) for r in audit["alternatives"])
                if audit
                else ()
            )
            if candidates:
                scores, _ = model.predict_many(candidates, (memory,) * len(candidates))
                results = []
                for candidate, logit, record in zip(
                    candidates, scores, audit["alternatives"], strict=True
                ):
                    forecast = _probabilities(logit, candidate)
                    analytic = analytic_forecast(candidate)
                    for target in record["outcomes"]:
                        target = ForecastTargets(**target)
                        branches.observe(episode.board_seed, "ssl", forecast, target)
                        branches.observe(episode.board_seed, "analytic", analytic, target)
                    results.append(
                        {
                            "action": asdict(candidate.action),
                            "ssl": asdict(forecast),
                            "analytic": asdict(analytic),
                            "observed": record["outcomes"],
                        }
                    )
                audit_cases.append(
                    {
                        "board_seed": episode.board_seed,
                        "seat": episode.seat,
                        "version": version,
                        "alternatives": results,
                    }
                )
            logits, mem = model.predict_many((row,), (memory,), (0,) if analyze else ())
            memory = mem[0]
            if analyze:
                factual.observe(
                    episode.board_seed, "ssl", _probabilities(logits[0], row), row.targets
                )
                factual.observe(episode.board_seed, "analytic", analytic_forecast(row), row.targets)
    return factual.report(), {"cases": audit_cases, "metrics": branches.report()}


def _hash(path: Path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _write_json(path: Path, contents) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(contents, indent=2, sort_keys=True, allow_nan=False) + "\n")
    temp.replace(path)


def _load_cohorts(out: Path, capture: dict, smoke: bool):
    expected = {"smoke": (7,)} if smoke else {"train": TRAIN_BOARDS, "dev": DEV_BOARDS}
    roles = {key: tuple(value) for key, value in capture["roles"].items()}
    if roles != expected or capture["parent_sha256"] != PARENT_SHA256:
        raise ValueError("SSL capture board roles or frozen parent changed")
    cohorts = defaultdict(list)
    jobs = {
        f"{role}/{board}-{seat}-{arm}.json.gz": (role, board, seat, arm)
        for role, boards in expected.items()
        for board in boards
        for seat in ((0, 3) if smoke else range(4))
        for arm in ("raw", "student")
    }
    if jobs.keys() != capture["episodes"].keys():
        raise ValueError("SSL capture is missing declared episodes")
    for name, (role, board, seat, arm) in jobs.items():
        path = out / name
        if capture["episodes"][name] != _hash(path):
            raise ValueError(f"SSL capture digest mismatch: {path}")
        episode = read_episode(path)
        if (episode.board_seed, episode.seat, episode.arm) != (board, seat, arm):
            raise ValueError(f"SSL capture metadata mismatch: {path}")
        cohorts[role].append(episode)
    return cohorts


def fit_study(out: Path, parent: Path, *, smoke: bool = False) -> dict:
    start = time.monotonic()
    torch.set_num_threads(1)
    out = Path(out)
    if (out / "ssl-summary.json").exists():
        raise FileExistsError(f"SSL fit already finished in {out}")
    capture_path = out / "capture-summary.json"
    capture = json.loads(capture_path.read_text())
    episodes = _load_cohorts(out, capture, smoke)
    train = episodes["smoke" if smoke else "train"]
    dev = episodes["smoke" if smoke else "dev"]
    policy = load_frozen_parent(parent)
    torch.manual_seed(_SEED)
    model = ForecastModel(policy)
    print(f"Loaded {len(train)} TRAIN and {len(dev)} calibration episodes", flush=True)
    losses = fit_forecast(model, train, epochs=1 if smoke else 4)
    metadata = {
        "parent_sha256": PARENT_SHA256,
        "capture_summary_sha256": _hash(capture_path),
        "model_source_sha256": _hash(Path(__file__)),
        "seed": _SEED,
        "train_episodes": len(train),
        "updates": len(losses),
        "smoke": smoke,
    }
    backbone = out / "ssl-backbone.pt"
    forecaster = out / "ssl-forecaster.pt"
    save_pretrained_backbone(policy, backbone, metadata)
    _write_tensor_file(forecaster, {"weights": model.state_dict(), "metadata": metadata})
    print(f"Saved backbone at {backbone}", flush=True)
    metrics, audit = evaluate_forecast(model, dev)
    _write_json(out / "paired-audit.json", audit)
    summary = {
        **metadata,
        "fit_losses": losses,
        "dev_episodes": len(dev),
        "calibration": metrics,
        "backbone_sha256": _hash(backbone),
        "forecaster_sha256": _hash(forecaster),
        "paired_audit_sha256": _hash(out / "paired-audit.json"),
        "paired_audit_cases": len(audit["cases"]),
        "seconds": round(time.monotonic() - start, 3),
    }
    _write_json(out / "ssl-summary.json", summary)
    return summary
