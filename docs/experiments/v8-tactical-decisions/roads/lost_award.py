"""Reconstruct actual award transfers on the revised independent panel's first surrendered win."""

import argparse
import json

import study
from completed_funding import CompletedFunding


def reconstruct():
    rows = study.read_rows(study.HERE / "funding-independent-games.jsonl.gz")
    row = next(
        r for r in rows if r["stock"]["winner"] == r["seat"] and r["roads"]["winner"] != r["seat"]
    )
    slot = {k: row[k] for k in study.SLOT}
    version = row["root"]["version"]
    branches = {}
    for name, observer in (("stock", True), ("roads", False)):
        raw, actions, history = study.game(slot, CompletedFunding(shadow=observer))
        assert (
            study.result(raw) == row[name]
            and study.sha(study.encode(actions)) == row[name]["trace"]
        )
        moves = [e for e in history if e["version"] >= version]
        owner = None
        transfers = []
        for e in moves:
            if e["holder"] != owner:
                transfers.append(e)
                owner = e["holder"]
        assert transfers[0]["holder"] == slot["seat"] and transfers[0]["version"] == version
        assert (
            owner == slot["seat"]
            if row[name + "_outcome"]["award_at_end"]
            else owner != slot["seat"]
        )
        branches[name] = {
            "outcome": row[name],
            "changes_in_award_owner": transfers,
            "winning_action": actions[-1],
        }
    return {**slot, "root_version": version, "named_site": row["target"], "branches": branches}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check"))
    mode = parser.parse_args().mode
    result = reconstruct()
    path = study.HERE / "lost-award.json"
    if mode == "run":
        study.dump(path, result)
    else:
        assert study.encode(result) == study.encode(json.loads(path.read_bytes()))
    print(result)
