"""Verify the pair values, release guard and actual occupancy at both sites for changed games."""

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def calculate(stage):
    data = gzip.decompress((HERE / (stage + "-games.jsonl.gz")).read_bytes())
    rows = list(map(json.loads, data.splitlines()))
    menu_counts = Counter()
    changes = []
    for row in rows:
        for menu in row["menus"]:
            choices = menu["pairs"]
            if not choices:
                menu_counts["no_two_priced_sites"] += 1
                continue
            menu_counts["paired_menus"] += 1
            if menu["award"]:
                menu_counts["equal_award_paired_menus"] += 1
            for c in choices:
                a, b = c["keep"], c["redirect"]
                assert a["first_site"] == b["second_site"] and a["second_site"] == b["first_site"]
                assert a["compatible"] == b["compatible"]
                menu_counts[
                    "compatible_comparisons" if a["compatible"] else "incompatible_comparisons"
                ] += 1
                for v in (a, b):
                    assert v["both_funded_by_six"] <= v["first_funded_by_six"]
                    if not v["compatible"]:
                        assert (
                            v["second_path"] is None
                            and v["both_funded_by_six"] == v["second_value"] == 0
                        )
                    assert math.isclose(
                        v["value"],
                        v["first_value"] + 0.75 * v["second_value"] - v["rival_concession"],
                        abs_tol=1e-12,
                    )
                assert math.isclose(c["advantage"], b["value"] - a["value"], abs_tol=1e-12)
            eligible = [c for c in choices if c["risk"] >= 0.08 and c["advantage"] >= 0.12]
            selected = (
                max(eligible, key=lambda c: (c["advantage"], -c["edge"]))["edge"]
                if eligible
                else menu["stock"]
            )
            assert selected == menu["selected"]
            menu_counts["disagreed_with_single_site"] += int(
                selected != menu["single_site_selected"]
            )
        r = row["root"]
        if r is None:
            continue
        old, new = r["stock_site"], r["target"]
        compare = next(p for p in r["pairs"] if p["edge"] == r["selected"])
        record = {
            "board": row["board"],
            "turn": r["turn"],
            "seat": row["seat"],
            "stock_edge": r["stock"],
            "new_edge": r["selected"],
            "primary_stock_site": old,
            "primary_new_site": new,
            "decision": compare,
        }
        for name in ("stock", "roads"):
            out = row[name + "_outcome"]
            record[name] = {
                k: {p: y[p] for p in ("label", "site", "actor", "vertex", "turn", "by_eight")}
                for k in ("stock_target", "selected_target")
                if (y := out[k])
            }
            record[name].update(
                focal_win=row[name]["winner"] == row["seat"], score=row[name]["points"][row["seat"]]
            )
        changes.append(record)
    return {
        "stage": stage,
        "journal_sha256": hashlib.sha256(data).hexdigest(),
        "menus": dict(menu_counts),
        "changes": changes,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    p.add_argument("--stage", choices=("screen", "confirmation", "archive"), default="screen")
    args = p.parse_args()
    result = calculate(args.stage)
    path = HERE / (args.stage + "-decisions.json")
    if args.mode == "run":
        path.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(path.read_bytes())
    print(result["menus"], "changed", len(result["changes"]))


if __name__ == "__main__":
    main()
