"""Independent verification of the stored legal road forks, discounted port uses and tallies."""
import json

from roads import P, HERE, root_info, source_manifest, load, write


def verify(role):
    directory = HERE / role
    manifest = load(directory / "manifest.json")
    assert manifest["source_hashes"] == source_manifest()
    cases = [load(f) for f in (directory / "cases").glob("*.json")]
    assert sorted(tuple(job) for job in manifest["jobs"]) == sorted(
        (row["name"], row["rotation"], row["domain"]) for row in cases
    )
    summaries = load(directory / "summary.json")
    harbor_totals = {}
    rolls_checked = 0
    for name in P["roots"]:
        board, caio, (site, road, menu) = root_info(name)
        rows = [r for r in cases if r["name"] == name]
        seat = P["focal_seat"][name] - 1
        expected = [[0, "BUILD_INITIAL_SETTLEMENT", caio[0]], [0,"BUILD_INITIAL_ROAD",caio[1]]] if caio else []
        expected.append([seat,"BUILD_INITIAL_SETTLEMENT",site])
        harbor_totals[name] = {}
        for row in rows:
            raw, human = row["raw"], row["human"]
            assert raw["tape_seed"] == human["tape_seed"]
            shared = min(len(raw["rolls"]), len(human["rolls"]))
            assert raw["rolls"][:shared] == human["rolls"][:shared]
            rolls_checked += shared
            assert raw["root"]["legal"] == human["root"]["legal"] == sorted(menu)
            assert raw["root"]["human"] == human["root"]["chosen"] == road
            assert raw["root"]["chosen"] == human["root"]["raw"]
            assert raw["root"]["chosen"] != human["root"]["chosen"]
            assert raw["setup"][:len(expected)] == human["setup"][:len(expected)] == expected
            for arm in P["arms"]:
                game = row[arm]
                assert game["setup"][len(expected)] == [seat, "BUILD_INITIAL_ROAD", game["root"]["chosen"]]
                assert game["won"] == (game["winner"] == seat)
                arm_output = harbor_totals[name].setdefault(arm,{})
                targets = game["root"]["contact_vertices"][str(road)]
                own = {target for actor, kind, target in game["setup"]
                       if actor == seat and kind == "BUILD_INITIAL_SETTLEMENT"}
                own.update(site for site, _ in game["focal_later_settlements"])
                reached = {int(v) for v in game["metrics"]["published"]["contact_settled_by_roll"]}
                assert reached == own.intersection(targets)
                candidate_harbors = set()
                for vertex in targets:
                    p, = [p for p in board.ports if vertex in p.vertices]
                    port = tuple(sorted(p.vertices))
                    candidate_harbors.add(port)
                    ids = arm_output.setdefault(str(vertex),{"port":port,"resource":p.resource,
                        "ratio":p.ratio,"contact_settled_games":0,"harbor_owned_games":0,
                        "unique_harbor_use_games":0,"eligible_harbor_use_games":0})
                    ids["contact_settled_games"] += int(vertex in reached)
                    ids["harbor_owned_games"] += int(bool(own.intersection(port)))
                    eligible, unique = False, False
                    for _, _, _, possible in game["discounted_trades"]:
                        plausible = set(map(tuple,possible))
                        eligible |= port in plausible
                        unique |= {port} == plausible
                    ids["unique_harbor_use_games"] += int(unique)
                    ids["eligible_harbor_use_games"] += int(eligible)
                attributable = [t for t in game["discounted_trades"]
                                if set(map(tuple,t[3])) <= candidate_harbors]
                m = game["metrics"]["published"]
                assert len(attributable) == m["attributable_trades"]
                assert m["first_attributable_trade_roll"] == (attributable[0][0] if attributable else None)
        for arm in P["arms"]:
            summary = summaries[name][arm]
            assert sum(c[arm]["won"] for c in rows) == summary["wins"]
            assert sum(c[arm]["first_point_roll"] is not None and c[arm]["first_point_roll"] <= 32 for c in rows) == summary["point_by_32"]
            assert sum(bool(c[arm]["metrics"]["published"]["contact_settled_by_roll"]) for c in rows) == summary["contact_settled_games"]
            assert sum(c[arm]["metrics"]["published"]["attributable_trades"] > 0 for c in rows) == summary["attributable_use_games"]
    return {"pairs":len(cases), "shared_rolls":rolls_checked, "harbors":harbor_totals}


if __name__ == "__main__":
    checked = {role:verify(role) for role in ("smoke","evaluation")}
    write(HERE/"verification.json",checked)
    print(json.dumps(checked["evaluation"],indent=2))
