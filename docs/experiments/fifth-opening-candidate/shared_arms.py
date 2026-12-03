"""Compare the three identical control policies on the two independent random-board panels."""

import argparse
import json
from pathlib import Path

import numpy as np


def read(path):
    return json.loads(path.read_text())


def paired_boards(folder, proposed, baseline):
    rows = {}
    for file in sorted((folder / "cases").glob("*.json")):
        c = read(file)
        scores = [c["outcomes"][c["arms"][arm]["branch"]]["won"] for arm in (proposed, baseline)]
        row = rows.setdefault(c["board"], {})
        assert c["seat"] not in row
        row[c["seat"]] = [int(s) for s in scores]
    assert len(rows) == 32 and all(sorted(r) == list(range(4)) for r in rows.values())
    return rows


def interval(data):
    rng = np.random.default_rng(198807)
    boot = []
    for panel in data:
        diffs = (panel[:, :, 0] - panel[:, :, 1]).mean(axis=1)
        boot.append(diffs[rng.integers(len(diffs), size=(20000, len(diffs)))].mean(axis=1))
    pooled = np.concatenate(data)
    delta = pooled[:, :, 0] - pooled[:, :, 1]
    return {"boards": len(pooled), "assignments": int(delta.size),
            "wins": pooled.sum(axis=(0, 1)).tolist(), "paired_gain": int((delta > 0).sum()),
            "paired_loss": int((delta < 0).sum()), "delta": float(delta.mean()),
            "ci95": np.quantile(np.mean(boot, axis=0), [.025, .975]).tolist()}


def summarize(root):
    result = {}
    for proposed, baseline in (("slate4", "recipe"), ("recipe5", "slate4"), ("recipe5", "recipe")):
        arrays = []
        used = set()
        report = {}
        for folder in ("fresh", "balanced-fresh"):
            boards = paired_boards(root / folder, proposed, baseline)
            assert used.isdisjoint(boards)
            used.update(boards)
            data = np.asarray([[seats[i] for i in range(4)] for _, seats in sorted(boards.items())])
            arrays.append(data)
            report[folder] = interval([data])
        report["pooled_random_boards"] = interval(arrays)
        result[f"{proposed}_vs_{baseline}"] = report
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    data = summarize(args.root)
    (args.root / "shared-arms.json").write_text(json.dumps(data, indent=2) + "\n")
