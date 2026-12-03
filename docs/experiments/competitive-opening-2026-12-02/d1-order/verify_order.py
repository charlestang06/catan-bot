"""Recount the D1 order contrast from the archived game journals."""

from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
protocol = json.loads((HERE / "protocol.json").read_text())
audit = json.loads((HERE.parent / "d1/result.json").read_text())
expected_sites = sorted([r["seat"] - 1, r["vertex"]] for r in audit["picks"])
expected_roads = sorted([r["seat"] - 1, r["road_edge"]] for r in audit["picks"])

for role in ("smoke", "evaluation"):
    path = HERE / role
    manifest = json.loads((path / "manifest.json").read_text())
    for name, digest in manifest["sha256"].items():
        assert sha256((HERE.parent / name).read_bytes()).hexdigest() == digest
    seeds = protocol["initialization_seeds"]
    domains = protocol["evaluation_domains"]
    if role == "smoke":
        seeds, domains = seeds[:1], [protocol["smoke_domain"]]
    rows = [json.loads(p.read_text()) for p in (path / "cases").glob("*.json")]
    assert sorted((r["initialization_seed"], r["domain"]) for r in rows) == list(product(seeds, domains))
    assert len({r["chance_seed"] for r in rows}) == len(rows)
    summary = json.loads((path / "summary.json").read_text())
    assert summary["pairs"] == len(rows)
    for row in rows:
        a, b = row["observed"], row["reversed"]
        assert a["setup"]["sites"] == b["setup"]["sites"] == expected_sites
        assert a["setup"]["roads"] == b["setup"]["roads"] == expected_roads
        assert a["setup"]["hands"][:3] == b["setup"]["hands"][:3]
        assert a["setup"]["hands"][3] == [1, 0, 1, 1, 0]
        assert b["setup"]["hands"][3] == [0, 0, 1, 0, 1]
        common = min(len(a["rolls"]), len(b["rolls"]))
        assert a["rolls"][:common] == b["rolls"][:common] and common > 0
        for game in (a, b):
            assert game["winner"] in range(4) and game["won"] == (game["winner"] == 3)
    for arm in ("observed", "reversed"):
        games = [r[arm] for r in rows]
        times = [min(g["first"].get(k, 999) for k in ("3:BUILD_SETTLEMENT", "3:BUILD_CITY"))
                 for g in games]
        assert sum(g["won"] for g in games) == summary[arm]["wins"]
        assert sum(t <= 32 for t in times) == summary[arm]["point_by_roll_32"]
        assert mean(min(32, t) for t in times) == summary[arm]["capped_mean_rolls_to_point_32"]
        assert mean(min(32, g["first_spend"] if g["first_spend"] is not None else 32)
                    for g in games) == summary[arm]["capped_mean_rolls_to_first_spend_32"]
    print(f"{role}: {len(rows)} matched pairs verified")
