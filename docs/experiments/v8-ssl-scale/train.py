"""Train and evaluate v8 dynamics forecasts with board-disjoint splits."""

import argparse
import gzip
import hashlib
import json
import runpy
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from colonist_rl.contracts import RESOURCES

HERE = Path(__file__).resolve().parent
PILOT = HERE.parent / "v8-ssl"
ORIGINAL = runpy.run_path(str(PILOT / "train.py"))
FIRST = 1013000000
AUX = (
    "vp_gain",
    "two_points",
    "upgrade_city",
    "new_building",
    "build_road",
    "dev_count_up",
    "army_gained",
    "road_award_gained",
)

RAW_FEATURES = (
    *ORIGINAL["FEATURES"],
    *(
        f"{prefix}_{resource.lower()}"
        for prefix in ("expected", "variance", "production", "port_ratio")
        for resource in RESOURCES
    ),
    *(
        f"{access}_{recipe}"
        for access in ("direct", "maritime")
        for recipe in ("settlement", "city", "road", "development")
    ),
    "longest_road",
    "played_knights",
    "has_longest_road",
    "has_largest_army",
    "settlements_left",
    "roads_left",
    "cities_left",
    "own_points",
    "turn",
    "unseen_vp",
    "unseen_knights",
    "unseen_other",
)
DYNAMIC_COLUMNS = (0, 1, 2, 4, 6, 7, 8, 41, 42, 43, 44, 45, 46, 47)
INPUT_FEATURES = (
    *RAW_FEATURES,
    *(
        f"{lag}_{RAW_FEATURES[col]}"
        for lag in ("change", "previous_change")
        for col in DYNAMIC_COLUMNS
    ),
    "fundable_settlement",
    "fundable_city",
    "fundable_road_award",
    "gap_to_leader",
    "starting_gain_logit",
    "starting_win_logit",
)


def pack(folder, target):
    paths = list(folder.glob("*.json.gz"))
    assert len(paths) == 2560
    with (
        target.with_suffix(".tmp").open("wb") as f,
        gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as z,
    ):
        for p in sorted(paths, key=lambda p: int(p.name.split(".")[0])):
            z.write(gzip.decompress(p.read_bytes()) + b"\n")
    target.with_suffix(".tmp").replace(target)


def split(boards):
    old = sorted((r for r in boards if r["board"] < FIRST), key=lambda x: x["board"])
    new = sorted((r for r in boards if r["board"] >= FIRST), key=lambda x: x["board"])
    assert len(boards) == len({r["layout"] for r in boards}) == 2560
    assert [r["board"] for r in old] == list(range(999342000, 999342512))
    assert [r["board"] for r in new] == list(range(FIRST, FIRST + 2048))
    return {
        "pilot_train": old[:256],
        "train": old[:256] + new[:1664],
        "valid": old[256:384] + new[1664:1792],
        "pilot_test": old[384:],
        "fresh_test": new[1792:],
    }


def extra_inputs(raw):
    # Current and prior observations only. No look-ahead into subsequent turns.
    prev = np.concatenate([raw[:1], raw[:-1]])
    past = np.concatenate([raw[:1], prev[:-1]])
    # Chance of paying each recipe including maritime trade, gated by building geometry.
    payable = raw[:, :, 37:41]
    geometry = raw[:, :, [6, 5, 7]]
    feasible = payable[:, :, :3] * geometry
    direct = (raw[:, :, 33:36] * geometry).max(2)
    # Start the main SSL head with access to a scoring purchase or an Army claim.
    gain = (
        0.035 + 0.38 * direct + 0.32 * feasible.max(2) + 0.10 * raw[:, :, 11] + 0.17 * raw[:, :, 8]
    ).clip(0.025, 0.96)
    gain_logit = np.log(gain / (1 - gain))
    leader = np.maximum(raw[:, :, 0].max(axis=1, keepdims=True), raw[:, :, 48])
    # A public one-rotation hazard supplies a starting point for the rare win class.
    # It combines the pilot route calculation, newly affordable builds, and a VP card draw.
    unknown = raw[:, :, 50:53]
    next_vp = payable[:, :, 3] * unknown[:, :, 0] / np.maximum(1, unknown.sum(2))
    point_access = np.maximum(feasible.max(2), next_vp)
    already, with_point = raw[:, :, 9], raw[:, :, 10]
    chance = already + (with_point - already) * point_access
    hazard = (
        0.002 + 0.5 * raw[:, :, 12] + 0.45 * chance + 0.025 * np.maximum(raw[:, :, 0] - 6, 0)
    ).clip(0.001, 0.87)
    # Convert ordered rival hazards into logits relative to no opponent winning.
    survival = np.cumsum(np.log1p(-hazard)[:, ::-1], axis=1)[:, ::-1]
    relative_logit = np.log(hazard) - survival
    return np.concatenate(
        [
            raw,
            raw[:, :, DYNAMIC_COLUMNS] - prev[:, :, DYNAMIC_COLUMNS],
            prev[:, :, DYNAMIC_COLUMNS] - past[:, :, DYNAMIC_COLUMNS],
            feasible,
            leader[:, :, None] - raw[:, :, [0]],
            gain_logit[:, :, None],
            relative_logit[:, :, None],
        ],
        axis=2,
    )


def tensors(boards):
    xs, targets, survived, classes, groups = [], [], [], [], []
    for group, board in enumerate(boards):
        raw = board.get("raw")
        if raw is None:
            raw = np.array([e["x"] for e in board["ends"]], dtype=np.float32)
        assert raw.shape[1:] == (3, len(RAW_FEATURES)) and np.isfinite(raw).all()
        xs.append(extra_inputs(raw))
        n = len(raw)
        nxt = np.concatenate([raw[1:], raw[-1:]])
        diff = nxt - raw
        # Converting a settlement to a city returns the settlement piece.
        buildings = -(diff[:, :, 45] + diff[:, :, 47])
        targets.append(
            np.stack(
                [
                    diff[:, :, 0] > 0,
                    diff[:, :, 0] >= 2,
                    diff[:, :, 47] < 0,
                    buildings > 0,
                    diff[:, :, 46] < 0,
                    diff[:, :, 1] > 0,
                    diff[:, :, 44] > 0,
                    diff[:, :, 43] > 0,
                ],
                axis=2,
            )
        )
        survived.extend([True] * (n - 1) + [False])  # next own end-turn observation exists
        classes.extend([0] * (n - 1) + [board["final_class"]])
        groups.extend([group] * n)
    return (
        torch.from_numpy(np.concatenate(xs)),
        torch.from_numpy(np.concatenate(targets)).float(),
        torch.tensor(survived),
        torch.tensor(classes),
        torch.tensor(groups),
    )


class Dynamics(nn.Module):
    def __init__(self, width):
        super().__init__()
        self.encode = nn.Sequential(
            nn.Linear(width, 64), nn.LayerNorm(64), nn.SiLU(), nn.Linear(64, 48), nn.SiLU()
        )
        self.combine = nn.Sequential(nn.Linear(96, 48), nn.LayerNorm(48), nn.SiLU())
        self.dynamics = nn.Linear(48, len(AUX))
        self.win = nn.Linear(48, 1)

    def forward(self, x, forecast):
        h = self.encode(x)
        table = h.mean(1, keepdim=True).expand_as(h)
        h = self.combine(torch.cat([h, table], dim=2))
        if forecast:
            logits = self.dynamics(h)
            return torch.cat([logits[:, :, :1] + x[:, :, -2:-1], logits[:, :, 1:]], dim=2)
        return self.win(h).squeeze(-1) + x[:, :, -1]


def per_board(values, groups):
    return ORIGINAL["board_loss"](values, groups)


def arrays(ds, forecast):
    x, obs, mask, cls, g = ds
    return (x[mask], obs[mask], g[mask]) if forecast else (x, cls, g)


def task_loss(scores, y, forecast, aux=False):
    if forecast:
        loss = F.binary_cross_entropy_with_logits(scores, y, reduction="none").mean(1)
        return loss[:, 0] + 0.35 * loss[:, 1:].mean(1) if aux else loss[:, 0]
    return F.cross_entropy(F.pad(scores, (1, 0)), y, reduction="none")


def fit(model, train, valid, forecast, seed):
    x, y, g = arrays(train, forecast)
    vx, vy, vg = arrays(valid, forecast)
    weight = len(g) / (len(g.unique()) * g.bincount()[g])
    opt = torch.optim.AdamW(model.parameters(), lr=0.0015, weight_decay=0.01)
    epochs = 32
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.00015)
    rng = torch.Generator().manual_seed(seed)
    best = float("inf")
    for epoch in range(1, epochs + 1):
        model.train()
        for batch in torch.randperm(len(g), generator=rng).split(512):
            opt.zero_grad()
            scores = model(x[batch], forecast)
            (weight[batch] * task_loss(scores, y[batch], forecast, True)).mean().backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
        schedule.step()
        with torch.no_grad():
            metric = per_board(task_loss(model(vx, forecast), vy, forecast), vg).mean().item()
        if metric < best:
            best, best_epoch = metric, epoch
            state = deepcopy(model.state_dict())
    model.load_state_dict(state)
    return {"valid_log_loss": best, "epoch": best_epoch}


def baseline(ds, forecast, ckpt, key):
    x, y, g = arrays(ds, forecast)
    model = ORIGINAL["Forecast"]()
    model.load_state_dict(ckpt[key])
    scores = model((x[:, :, :13] - ckpt["mean"]) / ckpt["scale"])
    truth = y[:, :, 0] if forecast else y
    return per_board(ORIGINAL["loss_rows"](scores, truth, forecast), g)


def scale(train, ds):
    x, _y, mask, _cl, _g = train
    mu = x[mask].mean((0, 1))
    sd = x[mask].std((0, 1)).clamp_min(0.025)
    mu[-2:], sd[-2:] = 0, 1  # retain both starting logits in their natural units
    return mu, sd, {k: (((v[0] - mu) / sd).clamp(-12, 12), *v[1:]) for k, v in ds.items()}


def fit_seed(training, validation, seed, transfer):
    torch.manual_seed(seed)
    model = Dynamics(training[0].shape[-1])
    ssl_stats = fit(model, training, validation, True, seed)
    saved = {"ssl": deepcopy(model.state_dict())}
    record = {"ssl": ssl_stats}
    if transfer:
        for name in ("pretrained", "scratch", "pretrained_64", "scratch_64"):
            # The first 64 training layouts are balanced across seat and field.
            labeled = training
            if name.endswith("_64"):
                subset = labeled[-1] < 64
                labeled = tuple(column[subset] for column in labeled)
            torch.manual_seed(seed + 10)
            net = Dynamics(training[0].shape[-1])
            if name.startswith("pretrained"):
                net.encode.load_state_dict(model.encode.state_dict())
                net.combine.load_state_dict(model.combine.state_dict())
            record[name] = fit(net, labeled, validation, False, seed + 1)
            saved[name] = deepcopy(net.state_dict())
    return saved, record


def fit_worker(job):
    folder, seed = job
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    training, validation = torch.load(folder / "data.pt", mmap=True, weights_only=True)
    saved, record = fit_seed(training, validation, seed, True)
    path = folder / f"seed-{seed}.pt"
    torch.save(saved, path)
    print("fit train", seed, record, flush=True)
    return path, record


def train_all(parts, workers=1):
    ds = {k: tensors(v) for k, v in parts.items()}
    report = {
        "games": {k: len(v) for k, v in parts.items()},
        "rows": {
            k: {"end_turns": len(v[0]), "nonterminal_transitions": int(v[2].sum())}
            for k, v in ds.items()
        },
        "validation": {},
        "test": {},
    }
    file = {
        "seeds": [19, 41, 67],
        "inputs": INPUT_FEATURES,
        "raw_inputs": RAW_FEATURES,
        "aux": AUX,
        "schema": 1,
    }
    # Refit the original 13-feature network with its published training recipe.
    d = ds["train"]
    old_mu = d[0][d[2], :, :13].mean((0, 1))
    old_sd = d[0][d[2], :, :13].std((0, 1)).clamp_min(1e-4)
    refit = {"mean": old_mu, "scale": old_sd}
    for forecast, key in ((True, "ssl"), (False, "pretrained")):
        batches = []
        for name in ("train", "valid"):
            x, y, g = arrays(ds[name], forecast)
            batches.append(((x[:, :, :13] - old_mu) / old_sd, y[:, :, 0] if forecast else y, g))
        torch.manual_seed(19 if forecast else 29)
        model = ORIGINAL["Forecast"]()
        if not forecast:
            source = ORIGINAL["Forecast"]()
            source.load_state_dict(refit["ssl"])
            model.encoder.load_state_dict(source.encoder.state_dict())
        epoch = ORIGINAL["fit"](model, *batches, forecast, 31)
        refit[key] = deepcopy(model.state_dict())
        report["validation"]["refit_" + key] = {"epoch": epoch}
    file["refit"] = refit
    for cohort, seeds in (("pilot_train", [19]), ("train", file["seeds"])):
        mu, sd, norm = scale(ds[cohort], ds)
        training, validation = norm[cohort], norm["valid"]
        if workers > 1 and len(seeds) > 1:
            # Share one read-only memory-mapped dataset. Each seed trains independently.
            with TemporaryDirectory() as directory, ProcessPoolExecutor(workers) as pool:
                folder = Path(directory)
                torch.save((training, validation), folder / "data.pt")
                trained = [
                    (torch.load(path, weights_only=True), record)
                    for path, record in pool.map(fit_worker, [(folder, seed) for seed in seeds])
                ]
        else:
            trained = [fit_seed(training, validation, seed, cohort == "train") for seed in seeds]
        runs = []
        for seed, (saved, record) in zip(seeds, trained, strict=True):
            runs.append(saved)
            report["validation"][f"{cohort}_{seed}"] = record
        file[cohort] = {"mean": mu, "scale": sd, "runs": runs}
    # Save/reload before scoring either test cohort.
    torch.save(file, HERE / "expanded.pt")
    report["test"] = evaluate(ds)
    return report


def win_calibration(points, probabilities, classes):
    # Each rival at an observed end turn contributes one probability and one outcome.
    events = classes[:, None] == torch.arange(1, 4)[None, :]
    cuts = {"below_7": points < 7, "7": points == 7, "8": points == 8, "9_plus": points >= 9}
    result = {}
    for name, mask in cuts.items():
        if mask.any():
            result[name] = {
                "rival_windows": int(mask.sum()),
                "wins": int(events[mask].sum()),
                "observed": events[mask].float().mean().item(),
                "predicted": probabilities[mask].mean().item(),
            }
    return result


def evaluate(ds):
    frozen = torch.load(PILOT / "forecast.pt", weights_only=True)
    checkpoint = torch.load(HERE / "expanded.pt", weights_only=True)
    test = {}
    with torch.no_grad():
        for role in ("pilot_test", "fresh_test"):
            result = {}
            for forecast, key in ((True, "ssl"), (False, "pretrained")):
                scores = {
                    "pilot": baseline(ds[role], forecast, frozen, key),
                    "data_only": baseline(ds[role], forecast, checkpoint["refit"], key),
                }
                x, y, g = arrays(ds[role], forecast)
                if forecast:
                    loss = F.binary_cross_entropy_with_logits(
                        x[:, :, -2], y[:, :, 0], reduction="none"
                    )
                    scores["unfitted_gain"] = per_board(loss.mean(1), g)
                else:
                    routes = HERE.parent / "v8-strategic-continuations/forecast"
                    prior = json.loads((routes / "results.json").read_bytes())["models"]["routes"]
                    fitted = runpy.run_path(str(routes / "score.py"))["fitted"]
                    p = torch.from_numpy(fitted(prior, x[:, :, :13].numpy(), "routes")).float()
                    scores["published_routes"] = per_board(
                        F.nll_loss(p.log(), y, reduction="none"), g
                    )
                    raw = F.pad(x[:, :, -1], (1, 0))
                    scores["unfitted_hazard"] = per_board(
                        F.cross_entropy(raw, y, reduction="none"), g
                    )
                for cohort in ("pilot_train", "train"):
                    if cohort == "pilot_train" and not forecast:
                        continue
                    pack = checkpoint[cohort]
                    z = ((x - pack["mean"]) / pack["scale"]).clamp(-12, 12)
                    for fit_name in (
                        [key]
                        if forecast or cohort == "pilot_train"
                        else [key, "scratch", "pretrained_64", "scratch_64"]
                    ):
                        predictions = []
                        for run in pack["runs"]:
                            net = Dynamics(z.shape[-1])
                            net.load_state_dict(run[fit_name])
                            raw = net(z, forecast)
                            predictions.append(
                                raw[:, :, 0].sigmoid()
                                if forecast
                                else F.pad(raw, (1, 0)).softmax(1)
                            )
                        if forecast and cohort == "train":
                            single = F.binary_cross_entropy(
                                predictions[0], y[:, :, 0], reduction="none"
                            ).mean(1)
                            scores["train_seed19_ssl"] = per_board(single, g)
                        pred = torch.stack(predictions).mean(0)
                        if cohort == "train" and fit_name == "pretrained":
                            result["rival_win_calibration_by_visible_vp"] = win_calibration(
                                x[:, :, 0], pred[:, 1:], y
                            )
                        losses = (
                            F.binary_cross_entropy(pred, y[:, :, 0], reduction="none").mean(1)
                            if forecast
                            else F.nll_loss(pred.clamp_min(1e-12).log(), y, reduction="none")
                        )
                        scores[cohort + "_" + fit_name] = per_board(losses, g)
                target = scores["train_" + key]
                result[key] = {
                    "log_loss": {k: v.mean().item() for k, v in scores.items()},
                    "expanded_minus_control": {
                        k: ORIGINAL["compare"](target, v)
                        for k, v in scores.items()
                        if k != "train_" + key and not k.endswith("_64")
                    },
                }
                if forecast:
                    result[key]["more_training_boards_at_seed19"] = ORIGINAL["compare"](
                        scores["train_seed19_ssl"], scores["pilot_train_ssl"]
                    )
                else:
                    result[key]["pretrained_minus_scratch_64"] = ORIGINAL["compare"](
                        scores["train_pretrained_64"], scores["train_scratch_64"]
                    )
            test[role] = result
    return test


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, help="pack the 2,560 completed games before fitting")
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--verify", action="store_true", help="rescore the saved checkpoint")
    args = parser.parse_args()
    corpus = HERE / "games.jsonl.gz"
    if args.pack:
        pack(args.pack, corpus)
    with gzip.open(corpus) as records:
        # Compact each game before reading the next. Boxed JSON floats would dominate memory.
        boards = []
        for board in map(json.loads, records):
            board["raw"] = np.array([e["x"] for e in board.pop("ends")], dtype=np.float32)
            boards.append(board)
        parts = split(boards)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    if args.verify:
        saved = json.loads((HERE / "results.json").read_bytes())
        assert hashlib.sha256(corpus.read_bytes()).hexdigest() == saved["corpus_sha256"]
        assert (
            evaluate({k: tensors(parts[k]) for k in ("pilot_test", "fresh_test")}) == saved["test"]
        )
        print("Reproduced both forecast holdouts from saved weights")
        return
    report = train_all(parts, args.workers)
    report["corpus_sha256"] = hashlib.sha256(corpus.read_bytes()).hexdigest()
    (HERE / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["test"], indent=2))


if __name__ == "__main__":
    main()
