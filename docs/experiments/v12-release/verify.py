"""Recount the V12 release panels from the original four-seat results."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import Path as ZipPath
from zipfile import ZipFile

import numpy as np

from colonist_rl.v9_research import digest, read, summarize

ARCHIVE = Path(__file__).with_name("qualification.zip")
ARCHIVE_SHA256 = "34f4417b2163ca4a4efb58f1066e2a49c65e84d71fd0fffb03a7547ae4c75cd9"


def verify_field(archive, name):
    field = archive / name
    manifest = read(field / "manifest.json")
    spec = manifest["spec"]
    results = read(field / "results.json")
    analysis = json.loads((field / "analysis.json").read_text())
    boards = spec["boards"]
    assignments = {f"{arm}/{board}" for arm in spec["arms"] for board in boards}
    assert set(results["artifacts"]) == assignments
    blocks = {}
    wins = {}
    for arm, policy in spec["arms"].items():
        wins[arm] = []
        for board in boards:
            key = results["artifacts"][f"{arm}/{board}"]
            block = read(archive / "cache" / f"{key}.json")
            binding = block["binding"]
            assert digest(binding) == key and binding["identity"] == manifest["identity"]
            assert binding["board"] == board and binding["policy"] == policy
            assert binding["opponents"] == spec["opponent_lineup"]
            for prop in ("max_game_steps", "market_rules", "leader_trade_audit",
                         "clockwise_trade_replies", "public_counter_terms", "public_bank_and_discards"):
                assert binding[prop] == spec[prop]
            # The archived evaluator bound clockwise replies at the block level.
            # Its rows repeat just these three market fields.
            assert len(block["rows"]) == 4 and {row["seat"] for row in block["rows"]} == set(range(4))
            for row in block["rows"]:
                assert row["board_seed"] == board
                for prop in ("market_rules", "public_counter_terms", "public_bank_and_discards"):
                    assert row[prop] == binding[prop]
                assert row["terminated"] and not row["truncated"]
                assert row["won"] == (row["winner"] == row["seat"])
                if arm != "incumbent":
                    worker = row["lanzenbrecher"][str(row["seat"])]
                    assert worker["fair"] and worker["model"] == manifest["identity"]["compact256-native"]
                    assert worker["iterations"] == 256 * worker["searches"] > 0
            wins[arm].append(sum(row["won"] for row in block["rows"]))
            blocks[arm, board] = block
        assert sum(wins[arm]) == analysis["arms"][arm]["wins"]
    assert summarize(spec, blocks)["comparisons"] == results["comparisons"]

    draws = np.random.default_rng(902612699).integers(len(boards), size=(30_000, len(boards)))
    for comparison, arms in analysis["comparisons"].items():
        candidate, baseline = comparison.split("_vs_")
        paired = (np.array(wins[candidate]) - wins[baseline]) / 4
        ci = np.percentile(paired[draws].mean(axis=1), [2.5, 97.5])
        recorded = arms["all"]["win_difference"]
        assert paired.mean() == recorded["mean"] and np.array_equal(ci, recorded["board95"])
        print(f"{name} {comparison}: {sum(wins[candidate])} vs {sum(wins[baseline])}"
              f" of {len(boards) * 4}; gain {100 * paired.mean():+.2f} pp"
              f" [{100 * ci[0]:+.2f}, {100 * ci[1]:+.2f}]")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?", default=ARCHIVE)
    archive_path = parser.parse_args().archive
    with archive_path.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == ARCHIVE_SHA256
    with ZipFile(archive_path) as archive:
        for name in ("public-confirmation", "release-v10", "release-v9"):
            verify_field(ZipPath(archive), name)
