"""Verify the competitive-menu forks and compare their nominees to the actual human picks."""

from collections import Counter
from pathlib import Path
import argparse
import json

from tournament import case_info, read, HUMAN


def audit(folder):
    manifest = read(folder / "manifest.json")
    seen = {}
    report = {}
    for name in manifest["spec"]["roots"]:
        _, seat, prefix, legal, human_site = case_info(name)
        if name.startswith("d1"):
            human_road = read(HUMAN / "d1/result.json")["picks"][seat]["road_edge"]
        else:
            historical = read(HUMAN / "brazil-2024-final-audit.json")["conditional_roots"]
            human_road = next(r["chosen_road_edge"] for r in historical
                              if r["caio_first_vertex"] == prefix[0][1] and r["felipe_settlement_number"] == 1)
        games = {arm: Counter() for arm in ("recipe", "slate4", "recipe5", "fallback5")}
        observed_first = {arm: set() for arm in games}
        for path in sorted((folder / "cases").glob(f"{name}-*.json")):
            c = read(path)
            job = (name, c["board"], c["domain"])
            assert job not in seen
            seen[job] = True
            select = c["selection"]
            root = c["root"]["observation"]
            assert seat == c["seat"] and c["human_site"] == human_site
            assert sorted(legal) == sorted(a["target"] for a in root["legal_actions"])
            assert set(legal) == {int(k) for k in select["candidates"]}
            assert sorted((p, v) for p,v,_ in prefix) == sorted((b["owner"], b["vertex"]) for b in root["buildings"])
            assert sorted((p, e) for p,_,e in prefix) == sorted((b["owner"], b["edge"]) for b in root["roads"])
            first_game = next(iter(c["outcomes"].values()))
            for arm, data in c["arms"].items():
                assert data["first_site"] == select["arms"][arm]
                game = c["outcomes"][data["branch"]]
                assert game["winner"] in range(4) and game["won"] == (game["winner"] == seat)
                n = min(len(first_game["rolls"]),len(game["rolls"]))
                assert n and game["rolls"][:n] == first_game["rolls"][:n]
                games[arm]["wins"] += game["won"]
                games[arm]["assignments"] += 1
                observed_first[arm].add(data["pair"][0])
            human = select["candidates"][str(human_site)]
            options = select["candidates"].values()
            ranks = {k: 1 + sum(v[k] > human[k] for v in options)
                     for k in ("recipe", "fallback_value", "score")}
            details = {
                "legal":len(legal), "human_site":human_site, "human_road":human_road,
                "planner_road_from_human_site":human["road"], "human_ranks":ranks,
                "slate4":select["slate4"], "recipe_extra":select["recipe_extra"],
                "fallback_extra":select["fallback_extra"], "nominal_choices":select["arms"],
            }
            if name in report:
                assert report[name] == details
            report[name] = details
        report[name]["actual_first_sites"] = {arm: sorted(v) for arm,v in observed_first.items()}
        report[name]["outcomes"] = games
    assert set(seen) == {tuple(row) for row in manifest["jobs"]}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    summary = audit(args.output)
    (args.output / "coverage.json").write_text(json.dumps(summary, indent=2) + "\n")
