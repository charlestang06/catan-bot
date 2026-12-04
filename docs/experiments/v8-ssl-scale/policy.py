"""Use a public v8 forecast for robber denial and opening development for setup."""

import json
from collections import Counter, deque

import numpy as np
import torch
from capture import HERE, features
from torch.nn import functional as F
from train import INPUT_FEATURES, Dynamics, extra_inputs

from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.opening_position_value import opening_slate, setup_stage
from colonist_rl.planner.robber_policy import choose_robber_action, score_robber_actions

ARMS = ("robber", "opening_cautious", "opening_active")
OPENING_THRESHOLDS = {"opening_cautious": 0.35, "opening_active": 0.12}


class LearnedForecast:
    def __init__(self):
        torch.set_num_threads(1)
        checkpoint = torch.load(HERE / "expanded.pt", weights_only=True)
        assert checkpoint["inputs"] == INPUT_FEATURES
        pack = checkpoint["train"]
        self.mean, self.scale = pack["mean"], pack["scale"]
        self.nets = []
        for run in pack["runs"]:
            pair = []
            for key in ("ssl", "pretrained"):
                net = Dynamics(len(self.mean))
                net.load_state_dict(run[key])
                pair.append(net.eval())
            self.nets.append(pair)
        opening = json.loads((HERE / "opening.json").read_bytes())
        self.opening_weights = np.asarray(opening["coef"]) / opening["scale"]

    @torch.inference_mode()
    def threats(self, history):
        inputs = extra_inputs(np.asarray(history, dtype=np.float32))[-1:]
        x = ((torch.from_numpy(inputs) - self.mean) / self.scale).clamp(-12, 12)
        gains = torch.stack([net(x, True)[:, :, 0].sigmoid() for net, _ in self.nets]).mean(0)
        wins = torch.stack(
            [F.pad(net(x, False), (1, 0)).softmax(1)[:, 1:] for _, net in self.nets]
        ).mean(0)
        weights = (0.08 + gains + 4.0 * wins)[0].tolist()
        return weights, gains[0].tolist(), wins[0].tolist()


class ForecastPlanner(PlannerPolicy):
    def __init__(self, learned, arm):
        super().__init__()
        self.learned = learned
        self.use_robber = not arm.endswith("_only")
        self.arm = arm.removesuffix("_only")
        if self.arm not in ARMS:
            raise ValueError(f"unknown intervention {arm}")
        self.ends = deque(maxlen=2)
        self.stats = Counter()
        self.decisions = []

    def act(self, view):
        stock = super().act(view)
        choice = stock
        if self.use_robber and stock.kind == "END_TURN":
            self.ends.append(features(view))
        elif self.arm in OPENING_THRESHOLDS and setup_stage(view) == 2:
            slate = opening_slate(view, stock)
            scores = [np.dot(s.features, self.learned.opening_weights) for s in slate]
            best = int(np.argmax(scores))
            if scores[best] > scores[0] + OPENING_THRESHOLDS[self.arm]:
                choice = slate[best].action
                details = {"predicted_economic_gain": float(scores[best] - scores[0])}
        elif self.use_robber and stock.kind == "MOVE_ROBBER" and len(view.legal_actions) > 1:
            risk, gains, wins = self.learned.threats([*self.ends, features(view)])
            scored = score_robber_actions(
                view, lambda p: risk[(p.player_id - view.player_id) % 4 - 1]
            )
            proposed = choose_robber_action(scored, stock, 0.015, 0.020)
            if proposed is not stock:
                # Require the learned denial weights to improve the case for switching.
                ordinary = dict(score_robber_actions(view))
                learned = dict(scored)
                if (learned[proposed] - learned[stock]) - (
                    ordinary[proposed] - ordinary[stock]
                ) >= 0.007:
                    choice = proposed
                    details = {"clockwise_point_gain": gains, "clockwise_imminent_win": wins}
        if choice is not stock:
            self.stats["fired"] += 1
            self.stats[stock.kind] += 1
            self.decisions.append(
                {
                    **details,
                    "turn": view.context.turn_number,
                    "version": view.context.version,
                    "kind": stock.kind,
                    "stock": [stock.target, stock.partner],
                    "selected": [choice.target, choice.partner],
                }
            )
        return choice
