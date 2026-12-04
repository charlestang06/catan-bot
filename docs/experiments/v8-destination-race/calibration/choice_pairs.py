"""Check whether the forecasts rank the two nominated destinations on the same live board."""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from model import distribution, features, fitted

HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parent / "forecast/holdout.jsonl.gz"


def label(pr, seat):
    e = pr["first"]
    if not e or e["offset"] >= 8:
        return "open"
    return ("own" if e["seat"] == seat else "rival") + (
        "_exact" if e["site"] == pr["site"] else "_adjacent"
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    a = p.parse_args()
    matches = []
    for b in map(json.loads, gzip.decompress(CAPTURE.read_bytes()).splitlines()):
        groups = defaultdict(list)
        for pr in b["projects"]:
            groups[pr["view"]["context"]["version"]].append(pr)
        seat = b["seat"]
        for version, projects in groups.items():
            if len(projects) < 2:
                continue
            assert len(projects) == 2 and projects[0]["view"] == projects[1]["view"]
            view = view_from_dict(
                {
                    "format": "colonist-rl.observation",
                    "version": 1,
                    "observation": dict(projects[0]["view"], board=b["public_board"]),
                }
            )
            rows = []
            for pr in projects:
                old, x = features(view, pr["site"])
                new = distribution(x, fitted())
                rivals = [i for i in range(8) if i % 4 != seat]
                rows.append(
                    {
                        "site": pr["site"],
                        "source": pr["enrollment"],
                        "actual": label(pr, seat),
                        "first": pr["first"],
                        "geometry_rival": pr["contest"][1],
                        "structural_rival": float(old[rivals].sum()),
                        "calibrated_rival": float(new[rivals].sum()),
                        "structural_own": float(old[seat]),
                        "calibrated_own": float(new[seat]),
                    }
                )
            matches.append(
                {
                    "board": b["board"],
                    "seat": seat,
                    "turn": view.context.turn_number,
                    "version": version,
                    "options": rows,
                }
            )
    scores = {}
    for task, keys in [
        ("rival", ("geometry_rival", "structural_rival", "calibrated_rival")),
        ("own_exact", ("structural_own", "calibrated_own")),
    ]:
        table = {k: Counter() for k in keys}
        board_ids = set()
        for r in matches:
            left, right = r["options"]
            l = left["actual"].startswith(task)
            rr = right["actual"].startswith(task)
            if l == rr:
                continue
            board_ids.add(r["board"])
            hi, lo = (left, right) if l else (right, left)
            for k in keys:
                gap = hi[k] - lo[k]
                table[k]["tie" if abs(gap) < 1e-12 else "correct" if gap > 0 else "wrong"] += 1
        scores[task] = {"boards": len(board_ids), "methods": {k: dict(v) for k, v in table.items()}}
    data = {
        "two_option_roots": len(matches),
        "two_option_boards": len({r["board"] for r in matches}),
        "rankings": scores,
        "roots": matches,
    }
    path = HERE / "choice-pairs.json"
    if a.mode == "run":
        path.write_text(json.dumps(data, indent=2) + "\n")
    else:
        assert data == json.loads(path.read_bytes())
    print(len(matches), scores, flush=True)


if __name__ == "__main__":
    main()
