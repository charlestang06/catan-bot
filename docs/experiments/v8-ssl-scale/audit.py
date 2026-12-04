"""Describe end-turn threat rankings and where paired match winners changed."""

import gzip
import json

import torch
from torch.nn import functional as F
from train import FIRST, HERE, ORIGINAL, PILOT, Dynamics, tensors


@torch.inference_mode()
def threat_rankings():
    with gzip.open(HERE / "games.jsonl.gz") as source:
        boards = [r for r in map(json.loads, source) if FIRST + 1792 <= r["board"] < FIRST + 2048]
    x, _, _, classes, _ = tensors(boards)
    positive = classes > 0
    x, classes = x[positive], classes[positive]
    pack = torch.load(HERE / "expanded.pt", weights_only=True)["train"]
    z = ((x - pack["mean"]) / pack["scale"]).clamp(-12, 12)
    wins, gains = [], []
    for state in pack["runs"]:
        model = Dynamics(z.shape[-1])
        model.load_state_dict(state["pretrained"])
        wins.append(F.pad(model(z, False), (1, 0)).softmax(1)[:, 1:])
        model.load_state_dict(state["ssl"])
        gains.append(model(z, True)[:, :, 0].sigmoid())
    win, gain = torch.stack(wins).mean(0), torch.stack(gains).mean(0)
    original = torch.load(PILOT / "forecast.pt", weights_only=True)
    pilot = ORIGINAL["Forecast"]()
    pilot.load_state_dict(original["pretrained"])
    scores = {
        "stock_vp_card_term": 0.26 * x[:, :, 0] + 0.035 * x[:, :, 1],
        "pilot_win": pilot((x[:, :, :13] - original["mean"]) / original["scale"]),
        "expanded_win": win,
        "deployed_rival_weights": 0.08 + gain + 4 * win,
    }
    credits = {}
    for name, values in scores.items():
        highest = values == values.max(dim=1, keepdim=True).values
        credit = highest[torch.arange(len(classes)), classes - 1] / highest.sum(1)
        credits[name] = float(credit.sum())
    return {"rival_endings": len(classes), "first_place_credit": credits}


def winners():
    rows = []
    for name in ("confirmation", "replication"):
        with gzip.open(HERE / f"{name}-games.jsonl.gz") as source:
            rows.extend(map(json.loads, source))
    changes = [r for r in rows if r["stock_winner"] != r["variant_winner"]]
    return {
        "boards": len(rows),
        "action_trace_changed": sum(bool(r["decisions"]) for r in rows),
        "winner_changed": len(changes),
        "changed_between_two_opponents": sum(
            r["seat"] not in (r["stock_winner"], r["variant_winner"]) for r in changes
        ),
    }


if __name__ == "__main__":
    torch.set_num_threads(1)
    print(json.dumps({"rankings": threat_rankings(), "paired_winners": winners()}, indent=2))
