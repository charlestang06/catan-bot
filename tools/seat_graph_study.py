"""Four-player settlement-placement REINFORCE pilot with a matched SSL ablation."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import random
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean

import torch
from torch.nn import functional as F

from colonist_rl.contracts import Observation
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner import PlannerPolicy
from colonist_rl.race_action_effects import _key
from colonist_rl.race_ssl import post_roll_decision
from colonist_rl.seat_graph import SeatGraphPolicy
from tools.joint_strategy_match import SETUP_PROMPTS, ChanceTape, new_match

SETTLEMENT = "BUILD_INITIAL_SETTLEMENT"


@dataclass
class Decision:
    view: Observation
    index: int
    logp: float | None
    labels: dict[int, tuple[int, ...]] = field(default_factory=dict)


@dataclass
class Episode:
    board: int
    focal: int
    winner: int
    decisions: list[Decision]
    rolls: tuple


def board_splits(base, pretrain, rl, holdout):
    if min(pretrain, rl, holdout) < 1:
        raise ValueError("Each split needs at least one complete board")
    return {
        "pretrain": list(range(base, base + pretrain)),
        "rl": list(range(base + pretrain, base + pretrain + rl)),
        "holdout": list(range(base + pretrain + rl, base + pretrain + rl + holdout)),
    }


def observe_consequences(driver, policies, tape, view, candidate):
    """Engine forks supply labels. Only the mover's own later hand leaves this function."""
    branch, stocks, chance = deepcopy((driver, policies, tape))
    current, action = branch.view, candidate
    for _ in range(200):
        result = chance.step(branch, current, action)
        if result.terminated or result.truncated:
            raise RuntimeError("Game ended before the first own post-roll decision")
        current = branch.view
        if current.player_id == view.player_id and post_roll_decision(current):
            return tuple(int(count > 0) for count in current.hand), tuple(chance.rolls)
        action = stocks[current.player_id].act(current)
    raise RuntimeError("No first ordinary own post-roll decision")


def shared_rolls(left, right):
    n = min(len(left), len(right))
    if left[:n] != right[:n]:
        raise RuntimeError("Paired branches saw different dice on a common turn")


def draft(board, focal, seed, *, model=None, self_play=False, capture=False):
    driver = new_match(board, focal, "heuristics")
    stocks = [PlannerPolicy() for _ in range(4)]
    tape = ChanceTape(_key(seed, board, focal), driver, reuse_observations=True)
    memory, decisions = {}, []
    while (view := driver.view).context.kind in SETUP_PROMPTS:
        seat = view.player_id
        stock = stocks[seat].act(view)
        action = stock
        if view.context.kind == SETTLEMENT:
            index = view.legal_actions.index(stock)
            logp = None
            if model is not None and (self_play or seat == focal):
                with torch.no_grad():
                    out = model(view, memory.get(seat))
                    memory[seat] = out.memory
                    if self_play:
                        gen = torch.Generator().manual_seed(
                            _key(seed, board, seat, view.context.version)
                        )
                        index = int(torch.multinomial(out.logits.softmax(0), 1, generator=gen))
                        logp = float(out.logits.log_softmax(0)[index])
                    else:
                        index = int(out.logits.argmax())
                action = view.legal_actions[index]
            row = Decision(view, index, logp)
            if capture:
                other = [i for i in range(len(view.legal_actions)) if i != index]
                alternate = random.Random(_key(seed, board, seat, view.context.version)).choice(
                    other
                )
                previous_rolls = ()
                for i in (index, alternate):
                    labels, rolls = observe_consequences(
                        driver, stocks, tape, view, view.legal_actions[i]
                    )
                    shared_rolls(previous_rolls, rolls)
                    previous_rolls = rolls
                    row.labels[i] = labels
            decisions.append(row)
        if action not in view.legal_actions:
            raise ValueError("Policy chose outside the player-visible legal menu")
        result = tape.step(driver, view, action)
        if result.terminated or result.truncated:
            raise ValueError("Game ended during setup")
    if len(decisions) != 8:
        raise ValueError("Expected eight placements in a four-player setup")
    return driver, stocks, tape, decisions


def play(board, focal, seed, **kwargs):
    driver, stocks, tape, decisions = draft(board, focal, seed, **kwargs)
    while True:
        view = driver.view
        action = stocks[view.player_id].act(view)
        if action not in view.legal_actions:
            raise ValueError("Continuation chose outside the legal menu")
        result = tape.step(driver, view, action)
        if result.terminated or result.truncated:
            if result.winner is None or result.truncated or driver.offers:
                raise ValueError("Expected a resolved game without domestic offers")
            return Episode(board, focal, result.winner, decisions, tuple(tape.rolls))


def outputs(model, episode):
    memory = {}
    for row in episode.decisions:
        seat = row.view.player_id
        out = model(row.view, memory.get(seat))
        memory[seat] = out.memory
        yield row, out, torch.tensor([(episode.winner - seat) % 4])


def pretrain_loss(model, episode, ssl):
    # Terminal labels apply only to the action played in the completed game.
    loss = []
    for row, out, winner in outputs(model, episode):
        value = F.cross_entropy(out.win_logits[None], winner)
        value += F.cross_entropy(out.action_win_logits[row.index][None], winner)
        if ssl:
            labels = torch.tensor(list(row.labels.values()), dtype=torch.float32)
            value += F.binary_cross_entropy_with_logits(out.aux_logits[list(row.labels)], labels)
        loss.append(value)
    return torch.stack(loss).mean()


def reinforce_loss(model, episodes):
    actor_losses, value_losses, reward = [], [], []
    for episode in episodes:
        for row, out, target in outputs(model, episode):
            if row.logp is None:
                raise ValueError("REINFORCE requires an action sampled by the current policy")
            logp = out.logits.log_softmax(0)[row.index]
            if not math.isclose(float(logp.detach()), row.logp, abs_tol=2e-5):
                raise ValueError("Stored behavior log probability differs from the current policy")
            won = float(episode.winner == row.view.player_id)
            # Use the pre-action, observer-specific value as a detached baseline.
            advantage = won - out.win_logits.softmax(0)[0].detach()
            actor_losses.append(-logp * advantage)
            value_losses.append(
                F.cross_entropy(out.win_logits[None], target)
                + F.cross_entropy(out.action_win_logits[row.index][None], target)
            )
            reward.append(won)
    actor = torch.stack(actor_losses).mean()
    critic = torch.stack(value_losses).mean()
    return actor + 0.5 * critic, {
        "sampled_legal_actions": len(reward),
        "seat_win_rewards": int(sum(reward)),
        "policy_loss": float(actor.detach()),
        "value_loss": float(critic.detach()),
    }


def parameter_digest(model):
    digest = hashlib.sha256()
    for name, tensor in model.state_dict().items():
        digest.update(name.encode())
        digest.update(tensor.detach().contiguous().numpy().tobytes())
    return digest.hexdigest()


@torch.no_grad()
def heldout_prediction(model, episodes):
    errors, contrasts, value_losses, action_value_losses = [], [], [], []
    for episode in episodes:
        for row, out, winner in outputs(model, episode):
            preds = out.aux_logits[list(row.labels)].sigmoid()
            labels = torch.tensor(list(row.labels.values()), dtype=torch.float32)
            errors.append(float((preds - labels).square().mean()))
            gap = labels[0] - labels[1]
            for feature in torch.nonzero(gap).flatten().tolist():
                signed = (preds[0, feature] - preds[1, feature]) * gap[feature]
                contrasts.append(float(signed))
            value_losses.append(float(F.cross_entropy(out.win_logits[None], winner)))
            action_value_losses.append(
                float(F.cross_entropy(out.action_win_logits[row.index][None], winner))
            )
    return {
        "paired_roots": len(errors),
        "possible_candidate_resource_contrasts": len(errors) * 5,
        "resource_brier": mean(errors),
        "features_whose_presence_changed_across_candidates": len(contrasts),
        "mean_prob_gap_in_observed_direction": mean(contrasts) if contrasts else None,
        "correct_directions": sum(gap > 0 for gap in contrasts),
        "tied_directions": sum(gap == 0 for gap in contrasts),
        "winner_log_loss": mean(value_losses),
        "chosen_action_winner_log_loss": mean(action_value_losses),
    }


def forecast_baselines(train_rows, test_rows):
    train_labels = [label for row in train_rows for label in row.labels.values()]
    freq = [mean(feature) for feature in zip(*train_labels, strict=True)]
    frequency_squared, persistence_squared = [], []
    for row in test_rows:
        for label in row.labels.values():
            frequency_squared.extend((x - y) ** 2 for x, y in zip(freq, label, strict=True))
            persistence_squared.extend(
                (int(n > 0) - y) ** 2 for n, y in zip(row.view.hand, label, strict=True)
            )
    return {
        "train_branch_resource_frequencies": freq,
        "resource_brier_train_frequency": mean(frequency_squared),
        "resource_brier_current_hand_persistence": mean(persistence_squared),
        "heldout_binary_labels": len(frequency_squared),
    }


def runtime_identity():
    return {
        "python": platform.python_version(),
        "torch": str(torch.__version__),
        "engine": verify_engine_installation(),
        "corrected_road_topology": True,
    }


def matched_results(rows):
    comparisons = {}
    for candidate, control in (("ssl_on", "ssl_off"), ("ssl_on", "stock"), ("ssl_off", "stock")):
        blocks = {}
        gained = lost = 0
        for row in rows:
            delta = int(row[candidate + "_winner"] == row["focal"]) - int(
                row[control + "_winner"] == row["focal"]
            )
            gained += delta > 0
            lost += delta < 0
            board = str(row["board"])
            blocks[board] = blocks.get(board, 0) + delta
        comparisons[f"{candidate}_minus_{control}"] = {
            "gained_wins": gained,
            "lost_wins": lost,
            "net_wins_by_board": blocks,
        }
    return comparisons


def fit(initial, tag, data, boards, args):
    model = deepcopy(initial)
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr)
    pretrain = []
    for _ in range(args.epochs):
        losses = []
        for episode in data:
            optimizer.zero_grad(set_to_none=True)
            loss = pretrain_loss(model, episode, tag == "ssl_on")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            losses.append(float(loss.detach()))
        pretrain.append(mean(losses))
    updates = []
    for start in range(0, len(boards), args.rl_batch):
        chunk = boards[start : start + args.rl_batch]
        rollouts = [play(board, 0, args.seed, model=model, self_play=True) for board in chunk]
        optimizer.zero_grad(set_to_none=True)
        loss, metrics = reinforce_loss(model, rollouts)
        loss.backward()
        metrics["actor_head_grad_norm"] = float(
            torch.cat(
                [p.grad.flatten() for p in model.actor.parameters() if p.grad is not None]
            ).norm()
        )
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        metrics["winners"] = [r.winner for r in rollouts]
        updates.append(metrics)
    path = args.checkpoint_dir / f"{tag}.pt"
    torch.save(
        {
            "hidden_size": args.hidden,
            "model_state": model.state_dict(),
            "seed": args.seed,
            "ssl": tag == "ssl_on",
        },
        path,
    )
    saved = torch.load(path, map_location="cpu", weights_only=True)
    loaded = SeatGraphPolicy(hidden_size=saved["hidden_size"])
    loaded.load_state_dict(saved["model_state"])
    if parameter_digest(loaded) != parameter_digest(model):
        raise ValueError("Saved checkpoint did not reproduce fitted weights")
    return loaded.eval(), {
        "pretrain_mean_loss_by_epoch": pretrain,
        "reinforce_updates": updates,
        "model_weights_sha256": parameter_digest(loaded),
        "checkpoint": str(path),
        "checkpoint_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def run(args):
    splits = board_splits(args.base, args.pretrain, args.rl, args.holdout)
    torch.set_num_threads(1)
    torch.manual_seed(args.seed)
    initial = SeatGraphPolicy(hidden_size=args.hidden)
    data = [play(board, 0, args.seed, capture=True) for board in splits["pretrain"]]
    models, training = {}, {}
    for tag in ("ssl_off", "ssl_on"):
        models[tag], training[tag] = fit(initial, tag, data, splits["rl"], args)
    reference, games = [], []
    for board in splits["holdout"]:
        for seat in range(4):
            baseline = play(board, seat, args.seed, capture=(seat == 0))
            if seat == 0:
                reference.append(baseline)
            row = {"board": board, "focal": seat, "stock_winner": baseline.winner}
            for tag, model in models.items():
                episode = play(board, seat, args.seed, model=model)
                shared_rolls(baseline.rolls, episode.rolls)
                row[tag + "_winner"] = episode.winner
                row[tag + "_sites"] = [
                    d.view.legal_actions[d.index].target
                    for d in episode.decisions
                    if d.view.player_id == seat
                ]
            games.append(row)
    return {
        "architecture": "SeatGraphPolicy",
        "runtime": runtime_identity(),
        "width": args.hidden,
        "controlled_decisions": "two initial settlement placements",
        "continuation": "All setup roads and all subsequent moves by public-planner-v8 in every seat; domestic offers disabled.",
        "ssl_target": "Presence of WOOD, BRICK, SHEEP, WHEAT, ORE at the first ordinary own post-roll decision, with v8 continuing after each of two paired candidate placements.",
        "rl_method": "Undiscounted complete-game REINFORCE, all four seats sampled during setup, terminal seat winner reward, detached pre-action critic baseline.",
        "splits": splits,
        "seed": args.seed,
        "learning_rate": args.lr,
        "pretrain_epochs": args.epochs,
        "rl_games_per_update": args.rl_batch,
        "initial_weights_sha256": parameter_digest(initial),
        "parameter_count": sum(p.numel() for p in initial.parameters()),
        "pretrain_terminal_games": len(data),
        "pretrain_factual_placements": len(data) * 8,
        "pretrain_branch_labels": sum(len(r.labels) for e in data for r in e.decisions),
        "training": training,
        "forecast_baselines": forecast_baselines(
            [r for ep in data for r in ep.decisions], [r for ep in reference for r in ep.decisions]
        ),
        "heldout_predictions": {k: heldout_prediction(m, reference) for k, m in models.items()},
        "heldout_games": games,
        "matched_results": matched_results(games),
        "heldout_focal_wins": {
            k: sum(r[k + "_winner"] == r["focal"] for r in games) for k in ("stock", *models)
        },
        "heldout_games_per_arm": len(games),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=int, default=426132000)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--pretrain", type=int, default=6)
    parser.add_argument("--rl", type=int, default=4)
    parser.add_argument("--holdout", type=int, default=2)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--rl-batch", type=int, default=2)
    parser.add_argument("--hidden", type=int, default=32)
    parser.add_argument("--lr", type=float, default=0.001)
    parser.add_argument("--checkpoint-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if (
        min(args.epochs, args.rl_batch, args.hidden) < 1
        or not math.isfinite(args.lr)
        or args.lr <= 0
    ):
        parser.error("width, learning rate, epochs and RL batch must be positive")
    args.checkpoint_dir.mkdir(parents=True, exist_ok=True)
    report = run(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
