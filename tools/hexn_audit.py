"""Recount HexN's published evaluation games. Run with --help for cache options."""

import argparse
import hashlib
import json
import math
import shutil
import statistics
import subprocess
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

SOURCE = (
    Path(__file__).resolve().parents[1] / "docs/experiments/hexn-reproduction/archive-source.json"
)


def verify(path, expected):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"SHA-256 mismatch: {path}")


def cached_file(cache, relative, manifest, fetch):
    path = cache / relative
    expected = manifest["files_sha256"][relative]
    if not path.exists() and fetch:
        base = (
            f"https://huggingface.co/datasets/{manifest['dataset']}/resolve/{manifest['revision']}"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            partial = Path(temp.name)
            try:
                with urllib.request.urlopen(f"{base}/{relative}", timeout=60) as response:
                    shutil.copyfileobj(response, temp)
                temp.close()
                verify(partial, expected)
                partial.replace(path)
            finally:
                partial.unlink(missing_ok=True)
    if not path.exists():
        raise FileNotFoundError(f"Missing {path}. Pass --fetch to populate the cache.")
    verify(path, expected)
    return path


def wilson95(wins, games):
    p = wins / games
    z = 1.959963984540054
    denominator = 1 + z**2 / games
    center = (p + z**2 / (2 * games)) / denominator
    radius = z * math.sqrt(p * (1 - p) / games + z**2 / (4 * games**2)) / denominator
    return [round(100 * (center - radius), 3), round(100 * (center + radius), 3)]


def banded_rating(opponents):
    """Fit the paper's fixed-scale logistic model to released anonymized rating bands."""
    scale = math.log(10) / 2305
    grid = range(1000, 5000)
    likelihoods = {}
    for rating in grid:
        # log(sigmoid(x)) = -log(1 + exp(-x)); negate x for a loss.
        likelihoods[rating] = -sum(
            math.log1p(math.exp((opponent - rating) * scale * (1 if won else -1)))
            for opponent, won in opponents
        )
    best = max(likelihoods, key=likelihoods.get)
    # Profile-likelihood 95% interval with one fitted parameter.
    inside = [r for r in grid if likelihoods[r] >= likelihoods[best] - 1.92]
    return {
        "rated_games": len(opponents),
        "performance_rating": best,
        "profile95": [inside[0], inside[-1]],
    }


def audit_ladder(path):
    wins, games, awards, resignations = 0, 0, 0, 0
    opponents = []
    with path.open() as stream:
        for line in stream:
            game = json.loads(line)
            result = game["result"]
            terminal, award = game["winner"], game["awarded"]
            if (terminal is None) == (award is None):
                raise ValueError("Expected either a board winner or an awarded winner")
            winner = award if terminal is None else terminal
            won = game["entrants"][winner] == "HexN-Ensemble"
            if won != result["won"] or (award is not None) != result["ended_early"]:
                raise ValueError("Ladder winner disagrees with the recorded outcome")
            wins += won
            games += 1
            awards += award is not None
            resignations += result["opponent_resigned"]
            if result["opponent_rating_value"] is not None:
                opponents.append((result["opponent_rating_value"], won))
    return {
        "games": games,
        "wins": wins,
        "win_pct": round(100 * wins / games, 3),
        "wilson95_pct": wilson95(wins, games),
        "awarded_games": awards,
        "opponent_resignations": resignations,
        "anonymized_bands": banded_rating(opponents),
    }


@dataclass(frozen=True)
class Game:
    board: bytes
    seat: int
    won: int


def board_estimate(outcomes):
    """Two games per independent board. Accept outcomes or matched differences."""
    pairs = [(a + b) / 2 for a, b in zip(outcomes[::2], outcomes[1::2], strict=True)]
    estimate = statistics.mean(pairs)
    margin = 1.96 * statistics.stdev(pairs) / math.sqrt(len(pairs))
    return (
        round(100 * estimate, 3),
        [round(100 * (estimate - margin), 3), round(100 * (estimate + margin), 3)],
    )


def read_cell(path):
    # One published cell at a time, at most 4,000 games. Propagate decompression errors.
    lines = iter(
        subprocess.run(
            ["zstd", "-dc", str(path)], check=True, stdout=subprocess.PIPE
        ).stdout.splitlines()
    )
    header = json.loads(next(lines))
    if header["kind"] != "header" or path.name != f"{header['cell']}.jsonl.zst":
        raise ValueError(f"Unexpected cell header: {path}")
    first = header["seats"][0]["name"]
    games = {}
    exhausted = 0
    for line in lines:
        row = json.loads(line)
        record = row["record"]
        index = row["index"]
        if index in games or row["board_index"] != index // 2:
            raise ValueError(f"Duplicate or mismatched game index {index} in {path}")
        winner = row["winner"]
        if (row["kind"], winner is None) not in {("game", False), ("exhausted", True)}:
            raise ValueError(f"Inconsistent game termination: {path}, game {index}")
        if record["winner"] != (row["seating"][winner] if winner is not None else None):
            raise ValueError(f"Summary and embedded winner disagree: {path}, game {index}")
        exhausted += winner is None
        # Check that paired assignments actually contain the same board and chance seed.
        board = [record[k] for k in ("seed", "layout", "terrain", "tokens", "ports", "rules")]
        fingerprint = hashlib.sha256(json.dumps(board, sort_keys=True).encode()).digest()
        seat = row["seating"][row["entrants"].index(first)]
        won = winner is not None and row["entrants"][winner] == first
        games[index] = Game(fingerprint, seat, int(won))
    if games.keys() != set(range(header["games"])):
        raise ValueError(f"Incomplete game assignments: {path}")
    ordered = [games[i] for i in range(len(games))]
    for a, b in zip(ordered[::2], ordered[1::2], strict=True):
        if a.board != b.board or a.seat == b.seat:
            raise ValueError(f"Board or seat swap mismatch: {path}")
    outcomes = [game.won for game in ordered]
    rate, interval = board_estimate(outcomes)
    return ordered, {
        "games": len(ordered),
        "boards": len(ordered) // 2,
        "wins": sum(outcomes),
        "win_pct": rate,
        "board_paired_95_pct": interval,
        "turn_cap_games": exhausted,
    }


def paired_contrast(treatment, control):
    differences = []
    for a, b in zip(treatment, control, strict=True):
        if (a.board, a.seat) != (b.board, b.seat):
            raise ValueError("Cannot compare different board or seat assignments")
        differences.append(a.won - b.won)
    estimate, interval = board_estimate(differences)
    return {
        "games_per_arm": len(differences),
        "boards": len(differences) // 2,
        "gained_wins": differences.count(1),
        "lost_wins": differences.count(-1),
        "difference_pp": estimate,
        "board_paired_95_pp": interval,
    }


def audit(cache, fetch=False):
    manifest = json.loads(SOURCE.read_text())
    cells, paired_cells = {}, {}
    contrasts = [
        ("fig3-setup-vs-catanrl", "fig3-none-vs-catanrl"),
        ("fig3-setup-vs-rehex", "fig3-none-vs-rehex"),
        ("fig3-full-vs-earlier", "fig3-none-vs-earlier"),
        ("control-ensemble-run-vs-rehex", "control-single-parent-vs-rehex"),
    ]
    required = {name for contrast in contrasts for name in contrast}
    for relative in manifest["files_sha256"]:
        path = cached_file(cache, relative, manifest, fetch)
        if path.name == "ladder-block.jsonl":
            ladder = audit_ladder(path)
            continue
        name = path.name.removesuffix(".jsonl.zst")
        games, cells[name] = read_cell(path)
        if name in required:
            paired_cells[name] = games
    comparisons = {}
    for treatment, control in contrasts:
        comparisons[f"{treatment} minus {control}"] = paired_contrast(
            paired_cells[treatment], paired_cells[control]
        )
    return {
        "dataset": manifest["dataset"],
        "revision": manifest["revision"],
        "ladder": ladder,
        "evaluation_games": sum(c["games"] for c in cells.values()),
        "cells": cells,
        "comparisons": comparisons,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, required=True, help="directory with eval/ and ladder/"
    )
    parser.add_argument("--fetch", action="store_true", help="download missing pinned source files")
    parser.add_argument("--output", type=Path, help="write JSON here (default: stdout)")
    args = parser.parse_args()
    if not shutil.which("zstd"):
        parser.error("the zstd command is required to decompress evaluation records")
    report = json.dumps(audit(args.cache, args.fetch), indent=2) + "\n"
    if args.output:
        args.output.write_text(report)
    else:
        print(report, end="")


if __name__ == "__main__":
    main()
