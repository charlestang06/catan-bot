"""Summarize the paired futures without treating repeated positions as new boards."""

import argparse
from collections import defaultdict

import study


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["board"]].append(r)
    summary = []
    for board, records in groups.items():
        assert len(records) == 4 and len({r["suffix_chance"] for r in records}) == 4
        ref = records[0]
        assert all(
            r["root"] == ref["root"]
            and r["target"] == ref["target"]
            and r["actual_edge"] == ref["actual_edge"]
            and r["deck"] == ref["deck"]
            for r in records
        )
        ds = [
            int(r["roads"]["winner"] == r["seat"]) - int(r["stock"]["winner"] == r["seat"])
            for r in records
        ]
        summary.append(
            {
                "board": board,
                "field": ref["field"],
                "seat": ref["seat"],
                "root_version": ref["root"]["version"],
                "from_edge": ref["root"]["stock"],
                "to_edge": ref["actual_edge"],
                "named_site": ref["target"],
                "gains": ds.count(1),
                "losses": ds.count(-1),
                "wins": {
                    a: sum(r[a]["winner"] == r["seat"] for r in records) for a in ("stock", "roads")
                },
                "sites_acquired": {
                    a: sum(r[a + "_outcome"]["acquired_turn"] is not None for r in records)
                    for a in ("stock", "roads")
                },
                "award_at_end": {
                    a: sum(r[a + "_outcome"]["award_at_end"] for r in records)
                    for a in ("stock", "roads")
                },
            }
        )
    return summary


def run():
    first = study.read_rows(study.HERE / "forks.jsonl.gz")
    revised = study.read_rows(study.HERE / "funding-forks.jsonl.gz")
    return {
        "known_forced": summarize([r for r in first if r["board"] == 811260029]),
        "original_fresh": summarize([r for r in first if r["board"] != 811260029]),
        "revised_independent": summarize(revised),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check"))
    args = parser.parse_args()
    result = run()
    path = study.HERE / "fork-results.json"
    if args.mode == "run":
        study.dump(path, result)
    else:
        import json

        assert result == json.loads(path.read_bytes())
    print(result)
