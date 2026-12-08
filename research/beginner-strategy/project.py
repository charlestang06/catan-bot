"""Check signed source blocks and make the compact, portable paper inputs."""

from __future__ import annotations
import argparse
import gzip
import hashlib
import json
import random
from pathlib import Path
from pairs import paper_choice

HERE = Path(__file__).parent
DATA = HERE / "data"
FIELDS = (
    "board_seed",
    "seat",
    "won",
    "winner",
    "terminated",
    "truncated",
    "final_table_turn",
    "final_actual_vp",
    "first_focal_city_turn",
    "focal_paid_builds",
    "settlement_claims",
    "road_award_history",
    "army_award_history",
    "final_public",
    "decision_latency_ms_mean",
    "decision_latency_ms_p95",
    "steps",
    "focal_offers",
    "focal_offers_accepted",
    "focal_cards_paid",
    "focal_cards_acquired",
)


def digest(x):
    return hashlib.sha256(
        json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def read(path):
    packet = json.loads(path.read_bytes())
    assert digest(packet["payload"]) == packet["sha256"], path
    return packet["payload"]


def load(stage, cache, arm):
    index = read(stage / "results.json")["artifacts"]
    manifest = read(stage / "manifest.json")
    boards = manifest["spec"]["boards"]
    for board in boards:
        key = index[f"{arm}/{board}"]
        block = read(cache / f"{key}.json")
        assert digest(block["binding"]) == key and block["binding"]["board"] == board
        assert block["binding"]["policy"] == manifest["spec"]["arms"][arm]
        for row in block["rows"]:
            assert row["board_seed"] == board
            yield row, key


def save(name, rows):
    DATA.mkdir(exist_ok=True)
    packed = "".join(json.dumps(r, separators=(",", ":"), sort_keys=True) + "\n" for r in rows)
    (DATA / name).write_bytes(gzip.compress(packed.encode(), mtime=0))


def enrollment(root):
    identities = {}
    stages = []
    fixed = [root / name for name in ("smoke", "development", "confirmation")]
    treatments = sorted(path.parent for path in (root / "pairs/out").glob("*/results.json"))
    for stage in fixed + treatments:
        manifest = read(stage / "manifest.json")
        results = read(stage / "results.json")
        identity = digest(manifest["identity"])
        identities[identity] = manifest["identity"]
        stages.append(
            dict(
                stage=str(stage.relative_to(root)),
                manifest_sha256=digest(manifest),
                results_sha256=digest(results),
                identity=identity,
                spec=manifest["spec"],
                blocks=results["artifacts"],
            )
        )
    return {"identities": identities, "stages": stages}


def project(row, key, stage):
    result = {k: row[k] for k in FIELDS}
    result.update(stage=stage, block=key)
    return result


def audit(row):
    tape = row["paper"]
    seat = row["seat"]
    assert len(tape["setup"]) == 16 and len({d["id"] for d in tape["deals"]}) == len(tape["deals"])
    own = [d for d in tape["deals"] if d["owner"] == seat]
    paid = [d["payment"] for d in own if d["payment"]]
    assert (len(own), len(paid), sum(sum(p[1]) for p in paid), sum(sum(p[2]) for p in paid)) == (
        row["focal_offers"],
        row["focal_offers_accepted"],
        row["focal_cards_paid"],
        row["focal_cards_acquired"],
    )
    buys = [
        (m["t"], m["k"], m.get("v"))
        for m in tape["moves"]
        if m["a"] == seat
        and not m.get("free")
        and m["k"] in {"BUILD_SETTLEMENT", "BUILD_ROAD", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"}
    ]
    assert buys == [(m["turn"], m["kind"], m["target"]) for m in row["focal_paid_builds"]]
    rolls = [m for m in tape["moves"] if m["k"] == "ROLL"]
    assert rolls[0]["a"] == tape["setup"][0][0] and rolls[0]["t"] == 6
    assert [m["a"] for m in rolls] == [i % 4 for i in range(len(rolls))]


def full(row, key, stage):
    audit(row)
    p = project(row, key, stage)
    p["paper"] = row["paper"]
    for deal in p["paper"]["deals"]:
        if deal["owner"] != row["seat"]:
            deal.pop("hand", None)
    return p


def outcome(r):
    turn = 6 + r["seat"]
    first = [m for m in r["focal_paid_builds"] if m["turn"] == turn]
    hand = next(m["h"] for m in r["paper"]["moves"] if m["a"] == r["seat"] and m["k"] == "ROLL")
    recipe = {
        "BUILD_ROAD": (1, 1, 0, 0, 0),
        "BUILD_SETTLEMENT": (1, 1, 1, 1, 0),
        "BUILD_CITY": (0, 0, 0, 2, 3),
        "BUY_DEVELOPMENT_CARD": (0, 0, 1, 1, 1),
    }
    covers = lambda h, c: all(x >= y for x, y in zip(h, c))
    terms = [d for d in r["paper"]["deals"] if d["owner"] == r["seat"] and d["t"] == turn]
    actions = [m for m in r["paper"]["moves"] if m["a"] == r["seat"] and m["t"] == turn]
    after_roll = list(hand)
    source = "no paid purchase"
    if r["seat"] == 0:
        # Release _key(board*4+seat,0,turn) and Catanatron's two randint calls.
        seed = int.from_bytes(
            hashlib.blake2b(f"{r['board_seed'] * 4}:0:{turn}".encode(), digest_size=8).digest()
        )
        rng = random.Random(seed)
        roll = rng.randint(1, 6) + rng.randint(1, 6)
        board = r["paper"]["board"]
        sites = [x[2] for x in r["paper"]["setup"] if x[:2] == [0, "BUILD_SETTLEMENT"]]
        for tile, corners in zip(board["tiles"], board["tile_vertices"]):
            if tile["number"] == roll and tile["resource"] != "DESERT":
                after_roll[("WOOD", "BRICK", "SHEEP", "WHEAT", "ORE").index(tile["resource"])] += (
                    len(set(sites) & set(corners))
                )
        if len(actions) > 1 and not terms:
            assert after_roll == actions[1]["h"], (r["board_seed"], roll, actions[:2])
        if first:
            cost = recipe[first[0]["kind"]]
            if covers(hand, cost):
                source = "starting hand covered it"
            elif covers(after_roll, cost):
                source = "first roll covered the shortfall"
            elif any(m["k"] == "MOVE_ROBBER" and m.get("victim") is not None for m in actions):
                source = "steal or exchange needed"
            else:
                source = "exchange needed"
    tape = r["paper"]
    site = [m[2] for m in tape["setup"] if m[:2] == [r["seat"], "BUILD_SETTLEMENT"]][-1]
    touching = [
        tile
        for tile, vertices in zip(tape["board"]["tiles"], tape["board"]["tile_vertices"])
        if site in vertices
    ]
    grant = [
        sum(t["resource"] == k for t in touching)
        for k in ("WOOD", "BRICK", "SHEEP", "WHEAT", "ORE")
    ]
    return dict(
        win=r["won"],
        first=bool(first),
        source=source,
        roadgrant=bool(grant[0] and grant[1]),
        grant=grant,
        second_site=site,
        second_pips=sum(6 - abs(7 - t["number"]) for t in touching if t["number"]),
        funded=any(covers(hand, cost) for cost in recipe.values()),
        fourth=any(
            m["turn"] <= turn + 12 and m["kind"] in ("BUILD_CITY", "BUILD_SETTLEMENT")
            for m in r["focal_paid_builds"]
        ),
        latency=r["decision_latency_ms_p95"],
        wall_seconds=r["gameplay_latency_seconds"],
        worker_fallback=any(worker["fallbacks"] for worker in r["lanzenbrecher"].values()),
        terminated=r["terminated"],
        truncated=r["truncated"],
        steps=r["steps"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["archive", "parity", "development", "pairs"])
    parser.add_argument("historical", type=Path)
    parser.add_argument("fresh", type=Path)
    args = parser.parse_args()
    hist, root = args.historical, args.fresh
    if args.phase == "archive":
        rows = [
            project(r, k, s)
            for s in ("screen-one", "screen-two", "confirmation")
            for r, k in load(hist / s, hist / "cache", "candidate")
        ]
        assert len(rows) == 752 and len({(r["board_seed"], r["seat"]) for r in rows}) == 752
        save("released.jsonl.gz", rows)
    elif args.phase == "parity":
        new = list(load(root / "smoke", root / "cache", "observed"))
        archive = {
            r["seat"]: r
            for r, k in load(hist / "screen-two", hist / "cache", "candidate")
            if r["board_seed"] == 902689200
        }
        for r, k in new:
            audit(r)
            for f in (*FIELDS, "counter_deals", "leader_exposure"):
                if "latency" not in f:
                    assert r[f] == archive[r["seat"]][f], (r["seat"], f)
        print("Matched four released seats and reconciled all posted and paid offers.")
    elif args.phase == "development":
        rows = [
            full(r, k, "development")
            for r, k in load(root / "development", root / "cache", "observed")
        ]
        assert len(rows) == 64
        save("observed.jsonl.gz", rows)
    else:
        pairs = []
        for r, key in load(root / "confirmation", root / "cache", "observed"):
            audit(r)
            seat = r["seat"]
            board = r["board_seed"]
            seq = r["paper"]["setup"]
            if seat not in (seq[0][0], seq[6][0]):
                continue
            changed, swap = paper_choice(r)
            alt, alt_key = r, key
            if changed:
                alt, alt_key = next(
                    (x, k)
                    for x, k in load(root / "pairs/out" / str(board), root / "cache", "observed")
                    if x["seat"] == seat
                )
                audit(alt)
                other = alt["paper"]["setup"]
                if swap:
                    assert [m[2] for m in other[6:10]] == swap and seq[:6] == other[:6]
                else:
                    assert seq[:14] == other[:14] and other[14][2] == seq[14][4]
            pairs.append(
                dict(
                    board=board,
                    seat=seat,
                    changed=changed,
                    stock=outcome(r),
                    alternative=outcome(alt),
                    keys=[key, alt_key],
                )
            )
        assert len(pairs) == 128 and len({(r["board"], r["seat"]) for r in pairs}) == 128
        save("pairs.jsonl.gz", pairs)
        evidence = enrollment(root)
        recorded = {k for stage in evidence["stages"] for k in stage["blocks"].values()}
        assert all(set(r["keys"]) <= recorded for r in pairs)
        save("enrollment.jsonl.gz", [evidence])


if __name__ == "__main__":
    main()
