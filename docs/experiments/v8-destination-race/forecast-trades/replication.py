"""Recalculate original forecast vs. the same train-only distance control on both test panels."""

import argparse
import json

import numpy as np
from evaluate import HERE, pivot, records
from score import cell, diff_summary, stratified_weights


def observations():
    old = records(HERE.parent / "forecast/holdout-predictions.jsonl.gz")
    first = []
    for r in old:
        first.append(
            {
                **r,
                "original4": sum(r["turn_mass"][1:4]),
                "original": r["nine"],
                "rival4": int(
                    bool(
                        r["first"] and r["first"]["offset"] < 4 and r["first"]["seat"] != r["seat"]
                    )
                ),
                "rival8": int(r["truth"] in (1, 2, 3, 5, 6, 7)),
            }
        )
    new = records(HERE / "fresh-predictions.jsonl.gz")
    manifest = json.loads((HERE.parent / "forecast/assignments.json").read_bytes())
    slots1 = manifest["schedules"]["holdout"]
    slots2 = json.loads((HERE / "assignments.json").read_bytes())["schedule"]
    return [(first, slots1), (new, slots2)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    a = p.parse_args()
    panels = observations()
    calibration = json.loads((HERE / "freeze.json").read_bytes())["fit"]["distances"]
    summary = {}
    for name, group in (("first", panels[:1]), ("fresh", panels[1:]), ("both", panels)):
        rows = [r for rs, _ in group for r in rs]
        slots = [s for _, ss in group for s in ss]
        assert len(slots) == len({s["layout"] for s in slots})
        weights = stratified_weights(rows, slots)
        result = {}
        for h in (4, 8):
            y = np.array([r["rival" + str(h)] for r in rows])
            structural = pivot(rows, "original", h)
            K = calibration[str(h)]
            distance = np.array([K["by_distance"].get(cell(r), K["prior"]) for r in rows])
            ds = np.square(structural - y)
            dd = np.square(distance - y)
            result[h] = {
                "closures": int(y.sum()),
                "original_brier": float(ds.mean()),
                "distance_brier": float(dd.mean()),
                **diff_summary(ds - dd, weights),
            }
        summary[name] = {"boards": len(slots), "projects": len(rows), "horizons": result}
    output = json.dumps(summary, indent=2, sort_keys=True) + "\n"
    path = HERE / "replication.json"
    if a.mode == "run":
        path.write_text(output)
    assert output == path.read_text()
    print(summary["both"], flush=True)


if __name__ == "__main__":
    main()
