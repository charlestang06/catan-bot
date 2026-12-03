"""Recount endpoint and mechanism numbers from the native game journals."""

import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE / name).read_bytes())


def journal(name, key):
    p = HERE / name
    data = gzip.decompress(p.read_bytes())
    assert hashlib.sha256(data).hexdigest() == key
    return list(map(json.loads, data.splitlines()))


def endpoint(f, seat):
    assert f["points"][f["winner"]] >= 10
    return int(f["winner"] == seat)


def main():
    for name, signature in read("candidate-lock.json").items():
        assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == signature
    arena = read("arena/summary.json")
    rows = journal("arena/games.jsonl.gz", arena["journal_sha256"])
    slots = read("positions/freeze.json")["schedule"]
    assert len(slots) == len(rows) == 128
    assert len({r["layout"] for r in [*slots, *rows]}) == 256
    for field in ("all", "peers", "mixed"):
        board_results = [r for r in rows if field == "all" or r["field"] == field]
        counts = {
            a: sum(endpoint(r[a], r["seat"]) for r in board_results)
            for a in ("stock", "priced", "army")
        }
        report = arena["panels"][field]
        assert counts == report["wins"]
        for base in ("stock", "priced"):
            pairs = [
                (endpoint(r["army"], r["seat"]), endpoint(r[base], r["seat"]))
                for r in board_results
            ]
            paired = report["paired"]["army_vs_" + base]
            assert len(paired["gained"]) == pairs.count((1, 0)) and len(
                paired["lost"]
            ) == pairs.count((0, 1))
    pos = read("positions/summary.json")
    quotes = {q["board"]: q for q in journal("positions/quotes.jsonl.gz", pos["quotes_sha256"])}
    pairs = journal("positions/pairs.jsonl.gz", pos["pairs_sha256"])
    total = Counter()
    draws = 0
    for r in pairs:
        q = quotes[r["board"]]
        seat = q["seat"]
        limit = q["turn"] + 16
        for f in r["futures"]:
            a, b = f["settlement"], f["card"]
            total["all_settle"] += endpoint(a, seat)
            total["all_card"] += endpoint(b, seat)
            if not (q["price"]["evaluated"] and b["first_card"] == "KNIGHT"):
                continue
            draws += 1
            transfers = [v for v in b["army_transfers"] if v["turn"] <= limit]
            holder = transfers[-1]["to"] if transfers else q["root_holder"]
            total["held_at_end"] += holder == seat
            total["city"] += any(t <= limit for t, _ in b["cities"])
            total["rival_finished"] += b["turn"] <= limit and b["winner"] != seat
            total["focal_finished"] += b["turn"] <= limit and b["winner"] == seat
    mechanism = pos["evaluated_knight_draws"]
    assert mechanism["knight_draws"] == draws
    if draws:
        for k in ("city", "held_at_end", "focal_finished", "rival_finished"):
            assert abs(total[k] / draws - mechanism["metrics"][k]["observed"]) < 1e-12

    depth = read("depth/results.json")
    extra = journal("depth/extra.jsonl.gz", depth["extra_pairs_sha256"])
    deeper = {r["board"]: r["futures"] for r in extra}
    disagreements = {q["board"] for q in quotes.values() if q["candidate"] != q["released"]}
    assert set(deeper) == disagreements and len(disagreements) == 2
    comparison = depth["index_0_to_31"]["by_board"]
    for r in pairs:
        if r["board"] not in disagreements:
            continue
        q = quotes[r["board"]]
        paths = r["futures"] + deeper[r["board"]]
        assert len(paths) == len({f["seed"] for f in paths}) == 32
        for label, choice in (("candidate", q["candidate"]), ("released", q["released"])):
            branch = "card" if choice else "settlement"
            assert (
                sum(endpoint(f[branch], q["seat"]) for f in paths)
                == comparison[str(r["board"])][label]["won"]
            )

    archive = read("archive/disagreement-summary.json")
    older = journal("archive/disagreement-pairs.jsonl.gz", archive["pairs_sha256"])
    selected = read("archive/disagreements.json")["selected"]
    assert (
        len(older) == len(selected) == min(read("archive/disagreements.json")["disagreements"], 8)
    )
    chosen, released = 0, 0
    for r, q in zip(older, selected, strict=True):
        assert q["board"] == r["board"] and q["candidate"] != q["released"]
        for f in r["futures"]:
            chosen += endpoint(f["card" if q["candidate"] else "settlement"], q["seat"])
            released += endpoint(f["settlement" if q["candidate"] else "card"], q["seat"])
    assert (chosen, released) == (
        archive["results"]["candidate"]["won"],
        archive["results"]["released"]["won"],
    )
    champ = read("championship/summary.json")
    tapes = journal("championship/games.jsonl.gz", champ["journal_sha256"])
    assert [r["tape"] for r in tapes] == list(range(80, 112))
    for arm, v in champ["results"].items():
        assert sum(endpoint(r["games"][arm], 0) for r in tapes) == v["wins"]
        assert (
            sum(r["games"][arm]["terminal_holder"] == 0 for r in tapes) == v["held_army_at_finish"]
        )
    print(
        len(rows),
        "matched complete boards,",
        len(pairs),
        "fresh purchase positions,",
        draws,
        "observed Knight draws in evaluated positions,",
        len(older),
        "prior positions with new futures,",
        len(tapes),
        "championship tapes",
    )


if __name__ == "__main__":
    main()
