"""Learn a rival-state encoder from successive public v8 end-turn observations."""

import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "v8-strategic-continuations/forecast/end-turns.jsonl.gz"
FEATURES = (
    "vp",
    "development_count",
    "resources",
    "distance",
    "yield",
    "city",
    "settlement",
    "road_award",
    "army_possible",
    "card_finish",
    "card_plus_one",
    "funded_point_share",
    "route_finish",
)


def examples(boards, forecast):
    xs, ys, groups = [], [], []
    for group, board in enumerate(boards):
        ends = board["ends"]
        for i, end in enumerate(ends):
            if forecast:
                if i + 1 == len(ends):
                    break  # A terminal observation cannot provide the same future boundary.
                future = ends[i + 1]
                assert future["turn"] == end["turn"] + 4
                target = [b[0] > a[0] for a, b in zip(end["x"], future["x"], strict=True)]
            else:
                target = board["final_class"] if i + 1 == len(ends) else 0
            xs.append(end["x"])
            ys.append(target)
            groups.append(group)
    return (
        torch.tensor(xs, dtype=torch.float32),
        torch.tensor(ys, dtype=torch.float32 if forecast else torch.long),
        torch.tensor(groups),
    )


class Forecast(nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = nn.Sequential(
            nn.Linear(len(FEATURES), 32), nn.ReLU(), nn.Linear(32, 16), nn.ReLU()
        )
        self.head = nn.Linear(16, 1)

    def forward(self, x):
        return self.head(self.encoder(x)).squeeze(-1)


def board_loss(values, groups):
    sums = torch.zeros(groups.max().item() + 1)
    return sums.scatter_add(0, groups, values) / groups.bincount()


def loss_rows(scores, y, forecast):
    if forecast:
        return F.binary_cross_entropy_with_logits(scores, y, reduction="none").mean(1)
    logits = F.pad(scores, (1, 0))  # class zero means surviving the rotation
    return F.cross_entropy(logits, y, reduction="none")


def fit(model, train, valid, forecast, seed):
    x, y, g = train
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.003)
    rng = torch.Generator().manual_seed(seed)
    weights = len(g) / (len(g.unique()) * g.bincount()[g])
    best = float("inf")
    for epoch in range(1, 41):
        for idx in torch.randperm(len(g), generator=rng).split(256):
            optimizer.zero_grad()
            loss = (loss_rows(model(x[idx]), y[idx], forecast) * weights[idx]).mean()
            loss.backward()
            optimizer.step()
        with torch.no_grad():
            vx, vy, vg = valid
            metric = board_loss(loss_rows(model(vx), vy, forecast), vg).mean().item()
        if metric < best:
            best, best_epoch = metric, epoch
            state = {k: v.detach().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(state)
    return best_epoch


def compare(a, b):
    # Negative differences favor a. Resample whole layouts to keep related turns together.
    delta = (a - b).numpy()
    ids = np.random.default_rng(42).integers(len(delta), size=(10000, len(delta)))
    return {
        "mean": float(delta.mean()),
        "ci95": np.quantile(delta[ids].mean(1), [0.025, 0.975]).tolist(),
    }


def main():
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    boards = sorted(
        map(json.loads, gzip.decompress(SOURCE.read_bytes()).splitlines()), key=lambda b: b["board"]
    )
    assert (
        len(boards)
        == len({b["layout"] for b in boards})
        == len({b["board"] for b in boards})
        == 512
    )
    parts = [boards[:256], boards[256:384], boards[384:]]
    raw = examples(parts[0], True)[0]
    mu, sigma = raw.mean((0, 1)), raw.std((0, 1)).clamp_min(1e-4)

    def dataset(forecast):
        return [
            ((x - mu) / sigma, y, g) for x, y, g in (examples(part, forecast) for part in parts)
        ]

    train, valid, (x, y, g) = dataset(True)
    torch.manual_seed(19)
    ssl = Forecast()
    epoch = fit(ssl, train, valid, True, 31)
    with torch.no_grad():
        probs = ssl(x).sigmoid()
        risk = board_loss(loss_rows(ssl(x), y, True), g)
        _, ty, tg = train
        prevalence = board_loss(ty.mean(1), tg).mean()
        const = torch.full_like(y, prevalence.item())
        baseline = board_loss(F.binary_cross_entropy(const, y, reduction="none").mean(1), g)
        results = {
            "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            "boards": [len(part) for part in parts],
            "transition_counts": [len(train[0]), len(valid[0]), len(x)],
            "target_positive_rate": y.mean().item(),
            "ssl_epoch": epoch,
            "ssl_log_loss": risk.mean().item(),
            "frequency_log_loss": baseline.mean().item(),
            "ssl_minus_frequency": compare(risk, baseline),
            "ssl_brier": board_loss((probs - y).square().mean(1), g).mean().item(),
            "frequency_brier": board_loss((const - y).square().mean(1), g).mean().item(),
        }
    payload = {"features": FEATURES, "mean": mu, "scale": sigma, "ssl": ssl.state_dict()}
    train, valid, (x, y, g) = dataset(False)
    results["downstream_test_turns"] = len(y)
    results["downstream"] = {}
    losses = {}
    for name in ("scratch", "pretrained"):
        torch.manual_seed(29)
        model = Forecast()
        if name == "pretrained":
            model.encoder.load_state_dict(ssl.encoder.state_dict())
        epoch = fit(model, train, valid, False, 31)
        with torch.no_grad():
            losses[name] = board_loss(loss_rows(model(x), y, False), g)
        results["downstream"][name] = {"epoch": epoch, "log_loss": losses[name].mean().item()}
        payload[name] = model.state_dict()
    results["pretrained_minus_scratch"] = compare(losses["pretrained"], losses["scratch"])
    torch.save(payload, HERE / "forecast.pt")
    loaded = torch.load(HERE / "forecast.pt", weights_only=True)
    restored = Forecast()
    for name in ("ssl", "pretrained", "scratch"):
        restored.load_state_dict(loaded[name])
        assert all(torch.equal(a, loaded[name][k]) for k, a in payload[name].items())
    (HERE / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
