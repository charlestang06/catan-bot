"""Cross-check the three independent schedules and recount winners from native journals."""

import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE / name).read_bytes())


def rows(name):
    return list(map(json.loads, gzip.decompress((HERE / name).read_bytes()).splitlines()))


def win(g, seat):
    assert len(g["points"]) == 4 and g["points"][g["winner"]] >= 10
    return g["winner"] == seat


def main():
    for file, digest in read("candidate-lock.json").items():
        assert digest == hashlib.sha256((HERE / file).read_bytes()).hexdigest()
    schedules = [
        read(p)["schedule"]
        for p in ("arena/schedule.json", "positions/freeze.json", "post-award/schedule.json")
    ]
    assert [len(p) for p in schedules] == [128, 128, 96]
    assert len({s["layout"] for p in schedules for s in p}) == 352
    assert len({s["board"] for p in schedules for s in p}) == 352
    for p in schedules:
        assert set(Counter((s["field"], s["seat"]) for s in p).values()) == {len(p) // 8}

    arena = rows("arena/games.jsonl.gz")
    assert [g["board"] for g in arena] == [s["board"] for s in schedules[0]]
    score = read("arena/summary.json")["panels"]["all"]
    for arm, count in score["wins"].items():
        assert sum(win(g[arm], g["seat"]) for g in arena) == count

    sample = {r["board"]: r["depth"] for r in read("positions/selection.json")["selected"]}
    prices = {r["board"]: r for r in rows("positions/quotes.jsonl.gz")}
    pairs = rows("positions/pairs.jsonl.gz")
    assert set(sample) == {b["board"] for b in pairs}
    for b in pairs:
        q = prices[b["board"]]
        assert len(b["futures"]) == sample[b["board"]]
        for f in b["futures"]:
            assert f["card"]["purchases"][0][2] == "BUY_DEVELOPMENT_CARD"
            assert f["settlement"]["purchases"][0][2:] == ["BUILD_SETTLEMENT", q["target"]]
            assert f["card"]["deck"] == f["settlement"]["deck"]
            for a in ("card", "settlement"):
                win(f[a], q["seat"])

    crossed = rows("post-award/crossed.jsonl.gz")
    compared = next(b["futures"] for b in pairs if b["board"] == 998733036)
    histogram = read("post-award/crossed-summary.json")
    assert len(crossed) == len(compared) == 12
    for c, f in zip(crossed, compared, strict=True):
        assert c["seed"] == f["seed"]
        for a in ("card", "settlement"):
            g = c[a]["plans"]["stock"]
            assert all(g[k] == f[a][k] for k in ("turn", "points", "winner", "rolls"))
    for a, plans in histogram.items():
        for k, m in plans.items():
            assert [sum(win(c[a]["plans"][k], i) for c in crossed) for i in range(4)] == m[
                "winner_counts"
            ]

    post = rows("post-award/native.jsonl.gz")
    public = {r["board"]: r["quote"] for r in rows("post-award/public.jsonl.gz")}
    roots = {r["board"]: r for r in rows("post-award/screen.jsonl.gz")}
    fresh = [b for b in post if not b["historical"]]
    assert {b["board"] for b in fresh} == set(read("post-award/selection.json")["boards"])
    assert set(public) == {b["board"] for b in post}
    assert len(post) == len(fresh) + 1
    prior = next(b for b in post if b["historical"])
    assert prior["board"] == 998614025 and len(prior["futures"]) == 24
    summary = read("post-award/summary.json")
    for key, group in (
        ("all_fresh", fresh),
        ("fresh_initial", [b for b in fresh if roots[b["board"]]["award"]["previous"] is None]),
        (
            "fresh_takeovers",
            [b for b in fresh if roots[b["board"]]["award"]["previous"] is not None],
        ),
        ("historical", [prior]),
    ):
        assert len(group) == summary[key]["roots"]
        for arm, m in summary[key].get("plans", {}).items():
            total = 0
            for b in group:
                mode = public[b["board"]]["plan"] if arm == "public_choice" else arm
                total += sum(win(f[mode], b["seat"]) for f in b["futures"])
            assert total == m["wins"]
    human = rows("tournament/claims.jsonl.gz")
    transfers = [r for r in human if r["previous"] is not None]
    assert (
        Counter(r["winning_role"] for r in transfers)
        == read("tournament/summary.json")["transfers"]["winning_role"]
    )
    print(
        f"Verified {len(arena) * 4} arena games, {sum(sample.values())} purchase pairs, "
        f"{sum(len(b['futures']) for b in fresh)} fresh post-award triples, "
        f"{len(prior['futures'])} historical triples and {len(transfers)} championship transfers."
    )


if __name__ == "__main__":
    main()
