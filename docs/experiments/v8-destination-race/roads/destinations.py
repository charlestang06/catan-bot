"""Compare both the acquired and relinquished destinations for every changed board."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def arrivals(item):
    if item is None:
        return None
    return {k: item[k] for k in ("site", "label", "actor", "vertex", "turn", "by_eight")}


def summarize():
    p = HERE / "screen-games.jsonl.gz"
    raw = gzip.decompress(p.read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    switches = []
    kinds = Counter()
    for row in rows:
        kinds.update(
            "equal_award" if item["award"] else "ordinary_destination" for item in row["menus"]
        )
        root = row["root"]
        if root is None:
            continue
        original = next((r for r in root["options"] if r["edge"] == root["stock"]), None)
        changed = next(r for r in root["options"] if r["edge"] == root["selected"])
        out = {
            "board": row["board"],
            "field": row["field"],
            "seat": row["seat"],
            "turn": root["turn"],
            "source_site": root["stock_site"],
            "new_site": root["target"],
            "stock_edge": root["stock"],
            "new_edge": root["selected"],
            "rival_closes_original_probability": original["probability"]["rival_first"]
            if original
            else None,
            "rival_closes_new_probability": changed["probability"]["rival_first"],
        }
        for name in ("stock", "roads"):
            branch = row[name + "_outcome"]
            out[name] = {
                "source_site": arrivals(branch["stock_target"]),
                "new_site": arrivals(branch["selected_target"]),
                "actual_later_settlements": branch["later_focal_sites"],
                "win": row[name]["winner"] == row["seat"],
            }
        switches.append(out)
    displaced = [
        r
        for r in switches
        if r["stock"]["source_site"] and r["stock"]["source_site"]["label"] == "own_exact"
    ]
    return {
        "journal_sha256": hashlib.sha256(raw).hexdigest(),
        "menus": dict(kinds),
        "stock_built_its_original_site": len(displaced),
        "of_these_rival_closed_the_original_after_redirect": sum(
            r["roads"]["source_site"]["label"].startswith("rival_") for r in displaced
        ),
        "switches": switches,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    mode = p.parse_args().mode
    path = HERE / "destinations.json"
    result = summarize()
    if mode == "run":
        path.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(path.read_bytes())
    print(
        result["menus"],
        len(result["switches"]),
        result["stock_built_its_original_site"],
        result["of_these_rival_closed_the_original_after_redirect"],
    )


if __name__ == "__main__":
    main()
