"""Train a two-player HexN-Zero policy with the author's pinned PPO and engine."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

PINS = {
    "HexN": "b1562f607c88478685705e4bf0eb48eded8d5d57",
    "HexSet": "fdea7029cb8484dfb882a385138083b215d8ecaa",
}
PAPER_PINS = {
    "HexN": "aee4336bed7b3e6ba108a3c3382bd97718eb6570",
    "HexSet": "8b9979fd14e18cd1d71ab1116ac0b55802c29878",
}
PROFILES = {"current": PINS, "paper": PAPER_PINS}
RULES = {"winning_points": 15, "discard_limit": 9, "friendly_robber": True, "balanced_dice": True}
LAW = json.dumps(
    {"presets": [{"weight": 1, "players": 2, **RULES, "board_mode": "spiral"}]},
    separators=(",", ":"),
)


def source_trees(sources: Path, fetch: bool, pins: dict[str, str] = PINS) -> None:
    """Stage a missing pin atomically. User-owned trees are only inspected."""
    for name, commit in pins.items():
        checkout = sources / name
        if not checkout.exists():
            if not fetch:
                raise ValueError(
                    f"Missing {checkout}. Pass --fetch to download the pinned sources."
                )
            sources.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=sources) as scratch:
                stage = Path(scratch) / name
                url = f"https://github.com/0xBrsm/{name}.git"
                subprocess.run(["git", "init", "--quiet", str(stage)], check=True)
                subprocess.run(
                    ["git", "fetch", "--quiet", "--depth=1", url, commit], cwd=stage, check=True
                )
                subprocess.run(
                    ["git", "checkout", "--quiet", "--detach", commit], cwd=stage, check=True
                )
                stage.rename(checkout)
        head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=checkout, text=True
        ).strip()
        changes = subprocess.check_output(["git", "status", "--porcelain"], cwd=checkout, text=True)
        if head != commit or changes:
            raise ValueError(f"{checkout} must be a clean checkout of {commit}.")


def ppo_flags(args: argparse.Namespace, directory: Path) -> list[str]:
    options = {
        "--players": 2,
        "--contract": "9d",
        "--width": 64,
        "--rounds": 3,
        "--messages": "pooled",
        "--no-attention": None,
        "--others": None,
        "--seed": args.seed,
        "--device": args.device,
        "--collect-workers": args.collect_workers,
        "--update-workers": 1,
        "--games-per-iteration": args.games_per_iteration,
        "--lanes": args.lanes,
        "--iterations": args.iterations,
        "--minibatch": args.minibatch,
        "--epochs": 4,
        "--micro-batch": args.micro_batch,
        "--clip": 0.2,
        "--lam": 0.9,
        "--learning-rate": 0.0006,
        "--entropy": 0.01,
        "--value-coefficient": 0.5,
        "--kl-break": 0.02,
        "--max-offers": 0,
        "--learner-no-trade": None,
        "--rules-mix": LAW,
        "--checkpoint-dir": directory,
    }
    if args.profile == "paper":
        # 0.54 supports the zero offer budget. All seats here are learners.
        del options["--learner-no-trade"]
    flags = []
    for flag, value in options.items():
        flags.append(flag)
        if value is not None:
            flags.append(str(value))
    return flags


def launch(
    directory: Path,
    sources: Path,
    flags: list[str],
    env: dict[str, str],
    iterations: int,
    pins: dict[str, str],
) -> None:
    py = sys.executable
    manifest = directory / "run.json"
    init = [py, "-m", "hexn.run.init", "--mode", "ppo", "--repo", str(sources / "HexN")]
    if manifest.exists():
        original = json.loads(manifest.read_text())
        if original["argv"] != flags or original["git_commit"] != pins["HexN"]:
            raise ValueError(f"{directory} holds a different configuration. Use another --run-dir.")
    else:
        if directory.exists() and any(directory.iterdir()):
            raise ValueError(f"{directory} already contains files and has no HexN run manifest.")
        subprocess.run(
            [*init, "--name", directory.name, "--runs-root", str(directory.parent), "--", *flags],
            check=True,
            env=env,
        )

    if (directory / f"iter-{iterations:05d}.pt").exists():
        return
    if (directory / "latest.pt").exists():
        # HexN freezes --resume too. Its original training manifest remains the
        # provenance of the run, and the temporary manifest reads its same files.
        with tempfile.TemporaryDirectory() as temporary:
            subprocess.run(
                [*init, "--name", "resume", "--runs-root", temporary, "--", *flags, "--resume"],
                check=True,
                env=env,
            )
            subprocess.run(
                [py, "-m", "hexn.ppo", str(Path(temporary) / "resume")], check=True, env=env
            )
    else:
        subprocess.run([py, "-m", "hexn.ppo", str(directory)], check=True, env=env)


def weight_digest(state: dict) -> str:
    """Compare model tensors independently of torch.save zip metadata."""
    digest = hashlib.sha256()
    for name, value in sorted(state.items()):
        tensor = value.detach().cpu().contiguous()
        digest.update(json.dumps([name, str(tensor.dtype), list(tensor.shape)]).encode() + b"\n")
        digest.update(tensor.numpy().tobytes())
    return digest.hexdigest()


def audit_games(archive: Path, seed: int, start: int) -> dict:
    counts = {"games": 0, "wins_by_seat": [0, 0], "turn_limit": 0, "action_limit": 0}
    digest = hashlib.sha256()
    with gzip.open(archive, "rt") as stream:
        for index, line in enumerate(stream, start):
            game = json.loads(line)
            outcome, record = game["outcome"], game["record"]
            if (
                game["players"] != 2
                or game["index"] != index
                or game["seed"] != seed
                or record["rules"] != RULES
                or outcome["trades"]
                or record["trades"]
                or outcome["winner"] != record["winner"]
            ):
                raise ValueError(f"Game identity, rules, trades or winner mismatch in {archive}")
            winner = outcome["winner"]
            if winner in (0, 1) and outcome["points"][winner] >= RULES["winning_points"]:
                counts["wins_by_seat"][winner] += 1
            elif winner is None and (outcome["exhausted"] or outcome["truncated"]):
                reason = "turn_limit" if outcome["exhausted"] else "action_limit"
                counts[reason] += 1
            else:
                raise ValueError(f"Unexpected outcome for game {index}: {outcome}")
            digest.update(json.dumps(game, sort_keys=True, separators=(",", ":")).encode() + b"\n")
            counts["games"] += 1
    return {**counts, "game_records_sha256": digest.hexdigest()}


def run_report(directory: Path, pins: dict[str, str] = PINS) -> dict:
    import numpy
    import torch

    manifest = json.loads((directory / "run.json").read_text())
    engine = manifest["engine"]["hexset"]
    observed = {"HexN": manifest["git_commit"], "HexSet": engine["git_commit"]}
    if observed != pins or manifest["git_dirty"] or engine["dirty"]:
        raise ValueError("Training manifest indicates different or modified upstream sources.")
    # These are checkpoints produced locally by the verified training program.
    final = torch.load(directory / "latest.pt", map_location="cpu", weights_only=True)
    config = final["args"]
    logs = {}
    for line in (directory / "log.jsonl").read_text().splitlines():
        row = json.loads(line)
        if "positions" in row:
            logs[row["iteration"]] = row
    n_updates = config["iterations"]
    if final["iteration"] != n_updates or set(logs) != set(range(n_updates)):
        raise ValueError("The training run has incomplete iterations.")

    iterations = []
    for i in range(n_updates):
        archive = directory / "games" / f"iter-{i:05d}.games.jsonl.gz"
        games_per_update = config["games_per_iteration"]
        counts = audit_games(archive, config["seed"], i * games_per_update)
        row = logs[i]
        if counts["games"] != row["games"] or counts["games"] != games_per_update:
            raise ValueError(f"Game count mismatch in {archive}")
        iterations.append(
            {
                **counts,
                **{
                    key: row[key]
                    for key in (
                        "iteration",
                        "games",
                        "positions",
                        "decisions",
                        "epochs_taken",
                        "batch_fingerprint",
                    )
                },
            }
        )
    totals = {
        k: sum(it[k] for it in iterations)
        for k in ("games", "turn_limit", "action_limit", "positions")
    }
    totals["wins_by_seat"] = [sum(it["wins_by_seat"][s] for it in iterations) for s in (0, 1)]
    if totals["games"] != final["games_played"]:
        raise ValueError("The archived game count differs from the checkpoint.")
    return {
        "pins": pins,
        "python": platform.python_version(),
        "torch": str(torch.__version__),
        "numpy": numpy.__version__,
        "machine": platform.machine(),
        "device": config["device"],
        "seed": config["seed"],
        "contract": final["model_config"],
        "rules": RULES,
        "ppo": {
            key: config[key]
            for key in (
                "iterations",
                "games_per_iteration",
                "minibatch",
                "micro_batch",
                "collect_workers",
                "lanes",
                "epochs",
                "learning_rate",
                "lam",
                "lr_schedule",
                "clip",
                "kl_break",
                "entropy",
                "value_coefficient",
                "max_offers",
                "learner_no_trade",
            )
            if key in config
        },
        "state_tensor_elements": sum(t.numel() for t in final["net"].values()),
        "board": "spiral",
        "domestic_trades": 0,
        "totals": totals,
        "iterations": iterations,
        "weights_sha256": weight_digest(final["net"]),
    }


def positive(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    base = Path("runs/hexn-reproduction")
    parser.add_argument(
        "--profile",
        choices=PROFILES,
        default="current",
        help="source releases, current (Nov 25) or paper (Nov 9)",
    )
    parser.add_argument(
        "--sources",
        type=Path,
        help="directory containing the pinned HexN and HexSet checkouts",
    )
    parser.add_argument("--fetch", action="store_true", help="download missing checkouts")
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--iterations", type=positive, default=2)
    parser.add_argument("--games-per-iteration", type=positive, default=8)
    parser.add_argument("--lanes", type=positive, default=8)
    parser.add_argument("--minibatch", type=positive, default=256)
    parser.add_argument("--micro-batch", type=positive, default=64)
    parser.add_argument("--collect-workers", type=positive, default=1)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--seed", type=int, default=20261203)
    args = parser.parse_args()
    if args.lanes > args.games_per_iteration or args.micro_batch > args.minibatch:
        parser.error("lanes must fit the game cohort and micro-batches must fit the minibatch")
    paper = args.profile == "paper"
    sources = (args.sources or base / ("paper-upstream" if paper else "upstream")).resolve()
    directory = (args.run_dir or base / ("paper-zero" if paper else "zero-smoke")).resolve()
    pins = PROFILES[args.profile]
    directory.parent.mkdir(parents=True, exist_ok=True)
    from filelock import FileLock  # installed with torch

    with FileLock(str(directory.parent / f".{directory.name}.lock"), timeout=0):
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join(str(sources / key) for key in pins),
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
        }
        if args.fetch:
            sources.mkdir(parents=True, exist_ok=True)
        if not sources.is_dir():
            parser.error(f"Missing {sources}. Pass --fetch to download the pinned sources.")
        with FileLock(str(sources / ".hexn-build.lock")):
            source_trees(sources, args.fetch, pins)
            subprocess.run(
                [sys.executable, "setup.py", "build_ext", "--inplace"],
                cwd=sources / "HexSet",
                check=True,
                env=env,
            )
        launch(directory, sources, ppo_flags(args, directory), env, args.iterations, pins)
        report = run_report(directory, pins)
        output = directory / "training-summary.json"
        stage = output.with_suffix(".tmp")
        stage.write_text(json.dumps(report, indent=2) + "\n")
        stage.replace(output)
        print(f"{output}: {report['totals']}")


if __name__ == "__main__":
    main()
