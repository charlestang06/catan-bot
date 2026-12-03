"""Aggregate the settlement screen and verify completed case coverage."""

import argparse
import json
from collections import Counter
from pathlib import Path
from random import Random
from statistics import mean


def scores(examples):
    positive = sum(label for label, _ in examples)
    bins = []
    for lo, hi in ((0, 0.001), (0.001, 0.10), (0.10, 0.30), (0.30, 0.60), (0.60, 1.01)):
        group = [(label, prob) for label, prob in examples if lo <= prob < hi]
        if group:
            bins.append({"range": [lo, hi], "n": len(group),
                         "predicted": mean(p for _, p in group), "observed": mean(y for y, _ in group)})
    return {
        "n": len(examples),
        "positives": positive,
        "mean_probability": mean(p for _, p in examples) if examples else None,
        "brier": mean((p - y) ** 2 for y, p in examples) if examples else None,
        "bins": bins,
    }


def summarize(directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    packets = []
    for board in manifest["boards"]:
        for seat in manifest["seats"]:
            packet = json.loads((directory / f"{board}-{seat}.json").read_text())
            assert (packet["board"], packet["seat"]) == (board, seat)
            packets.append(packet)
    counts = Counter()
    for packet in packets:
        counts.update(packet["counts"])
    rows = [row for packet in packets for row in packet["calibration"]]
    covered = [row for row in rows if row["forecast"] is not None]
    by_board = {
        board: [
            row for packet in packets if packet["board"] == board
            for row in packet["calibration"] if row["forecast"] is not None
        ] for board in manifest["boards"]
    }
    loss_deltas = [
        [
            (sum(row["forecast"].values()) - bool(row["events"])) ** 2
            - (sum(row["control"].values()) - bool(row["events"])) ** 2
            for row in group
        ] for group in by_board.values()
    ]
    rng = Random(221604)
    bootstrap = []
    for _ in range(5000):
        sample = [d for group in rng.choices(loss_deltas, k=len(loss_deltas)) for d in group]
        if sample:
            bootstrap.append(mean(sample))
    bootstrap.sort()
    constant_examples = []
    for board, group in by_board.items():
        remainder = [row for other, rows in by_board.items() if other != board for row in rows]
        if remainder:
            rate = mean(bool(row["events"]) for row in remainder)
            constant_examples.extend((bool(row["events"]), rate) for row in group)
    splits = []
    for packet in packets:
        for split in packet["splits"]:
            view = split["observation"]["observation"]
            control, forecast = (split["arms"][arm] for arm in ("control", "forecast"))
            assert control["action"] != forecast["action"]
            assert all(arm["action"] in view["legal_actions"] for arm in (control, forecast))
            assert control["rolls"][:len(forecast["rolls"])] == forecast["rolls"][:len(control["rolls"])]
            splits.append({"board": packet["board"], "seat": packet["seat"],
                           "turn": view["context"]["turn_number"], "version": view["context"]["version"],
                           "points": split["points"], "probabilities": split["probabilities"],
                           "arms": {name: {k: arm[k] for k in ("action", "winner", "won", "focal_vp", "window_builds")}
                                    for name, arm in split["arms"].items()}})
    return {
        "games": len(packets), "counts": counts,
        "games_with_contest_pass": sum(bool(packet["calibration"]) for packet in packets),
        "boards_with_contest_pass": len({packet["board"] for packet in packets if packet["calibration"]}),
        "calibration_covered": len(covered),
        "positive_windows": sum(bool(row["events"]) for row in rows),
        "exact_claim_windows": sum(any(v == row["site"] for _, v in row["events"]) for row in rows),
        "adjacent_block_windows": sum(any(v != row["site"] for _, v in row["events"]) for row in rows),
        "any_contested_site_denied_windows": sum(bool(row["all_events"]) for row in rows),
        "contested_site_windows": sum(len(row["all_sites"]) for row in rows),
        "contested_sites_denied": sum(len({site for site, _, _ in row["all_events"]}) for row in rows),
        "contested_sites_claimed_exactly": sum(
            len({site for site, _, vertex in row["all_events"] if site == vertex}) for row in rows
        ),
        "windows_ended_with_game": sum(row["ended"] for row in rows),
        "site_brier_delta_board_bootstrap_95": (
            [bootstrap[int(0.025 * len(bootstrap))], bootstrap[int(0.975 * len(bootstrap))]]
            if bootstrap else None
        ),
        "leave_one_board_out_base_rate_brier": scores(constant_examples)["brier"],
        "calibration": {
            arm: {
                "site": scores([(bool(row["events"]), sum(row[arm].values())) for row in covered]),
                "rival_site": scores([
                    (any(p == int(seat) for p, _ in row["events"]), probability)
                    for row in covered for seat, probability in row[arm].items()
                ]),
            }
            for arm in ("control", "forecast")
        },
        "wins": {arm: sum(s["arms"][arm]["won"] for s in splits) for arm in ("control", "forecast")},
        "splits": splits,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(summarize(parser.parse_args().directory), indent=2))
