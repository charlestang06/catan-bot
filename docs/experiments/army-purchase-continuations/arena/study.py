"""Play the frozen continuation policy and independently score the four matched arms."""

import argparse
import gzip
import json
import sys
from collections import Counter
from functools import cache
from itertools import combinations
from pathlib import Path
from statistics import mean
from unittest.mock import patch

import baseline as base

from tools.fast_paired_study import _configure_worker

HERE = base.HERE
ARMS = ("stock", "priced", "army", "continuation")
with patch.dict(sys.modules, {"baseline": base.original}):
    previous = base.original.load("registered_army_comparison", base.PRIOR / "arena/study.py")


@cache
def candidate():
    return base.original.load(
        "tested_purchase_continuation", HERE.parent / "candidate.py"
    ).ContinuationPlanner


def identity():
    policy = HERE.parent / "candidate.py"
    contract = HERE.parent / "candidate-lock.json"
    registered = json.loads((HERE / "schedule.json").read_bytes())[
        "disjoint_parallel_layout_digests"
    ]
    concurrent = {}
    for seed, name in (
        (998733000, "positions/freeze.json"),
        (998735000, "post-award/schedule.json"),
    ):
        path = HERE.parent / name
        slots = json.loads(path.read_bytes())["schedule"]
        assert registered[str(seed)] == base.sha(base.encode([s["layout"] for s in slots]))
        concurrent[name] = base.sha(path.read_bytes())
    return {
        "registration": base.sha((HERE / "schedule.json").read_bytes()),
        "continuation_policy": base.sha(policy.read_bytes()),
        "candidate_lock": base.sha(contract.read_bytes()),
        "candidate_local_imports": base.old.runtime_files([policy]),
        "parallel_position_schedules": concurrent,
        "race_and_sign_test": base.sha((base.PRIOR / "arena/study.py").read_bytes()),
        "scoring_and_collection": base.sha(Path(__file__).read_bytes()),
    }


def challenger(slot, work):
    game = base.original.play(slot, candidate()())
    base.save(work, f"{slot['board']}-continuation.json.gz", {"slot": slot, "game": game})
    return slot["board"]


def buy(decision):
    return base.old.buys_card(decision)


def assemble(slot, outcomes):
    stock, stock_events, _ = outcomes["stock"]
    opportunity = outcomes["priced"][2]
    record = {**slot, "decisions": {}, "purchases_after": {}}
    for arm in ARMS:
        game, events, quote = outcomes[arm]
        assert game["trace"] == base.sha(base.encode(events))
        assert game["winner"] in range(4) and game["points"][game["winner"]] >= 10
        assert stock["deck"] == game["deck"]
        assert all(a == b for a, b in zip(stock["rolls"], game["rolls"]))
        if arm != "stock":
            assert bool(quote) == bool(opportunity)
            if quote:
                assert all(quote[k] == opportunity[k] for k in ("version", "turn", "stock", "hand"))
            base.old.validate_intervention(stock_events, events, quote)
            record["decisions"][arm] = quote
        record[arm] = game
        if opportunity:
            record["purchases_after"][arm] = previous.race(game, events, slot, opportunity)
    for a, b in combinations(ARMS, 2):
        same = buy(record["decisions"].get(a)) == buy(record["decisions"].get(b))
        assert same == (outcomes[a][1] == outcomes[b][1])
        if same:
            assert record[a] == record[b]
    return record


def cached(slot, work):
    controls = base.read(work, f"{slot['board']}-controls.json.gz")
    treatment = base.read(work, f"{slot['board']}-continuation.json.gz")
    assert controls["slot"] == treatment["slot"] == slot
    return assemble(slot, {**controls["games"], "continuation": treatment["game"]})


def panel(rows):
    counts = Counter((r["field"], r["seat"]) for r in rows)
    assert set(counts.values()) == {16}
    paired = {}
    for a, b in (
        ("continuation", "stock"),
        ("continuation", "priced"),
        ("continuation", "army"),
        ("priced", "stock"),
        ("army", "stock"),
    ):
        comparison = base.old.previous.paired_delta(rows, a, b, base.DOMAIN)
        comparison["exact_p_two_sided"] = previous.sign_test(
            len(comparison["gained"]), len(comparison["lost"])
        )
        comparison["different_first_move"] = sum(
            buy(r["decisions"].get(a)) != buy(r["decisions"].get(b)) for r in rows
        )
        comparison["different_table_winner"] = sum(r[a]["winner"] != r[b]["winner"] for r in rows)
        paired[f"{a}_vs_{b}"] = comparison
    eligible = [r for r in rows if r["decisions"]["continuation"]]
    mechanism = {}
    for name in ARMS:
        n = Counter()
        for r in eligible:
            start = r["decisions"]["continuation"]["turn"]
            data = r["purchases_after"][name]
            for metric, event in (
                ("exact_site", "first_build_of_target"),
                ("next_city", "focal_next_city"),
                ("army_claim", "focal_next_army_claim"),
            ):
                when = data[event]
                n[metric + "_eventually"] += when is not None
                n[metric + "_by_four"] += when is not None and when <= start + 16
            n["army_at_finish"] += data["focal_holds_army_at_end"]
            n["rival_finished_by_four"] += (
                r[name]["winner"] != r["seat"] and r[name]["turn"] <= start + 16
            )
        mechanism[name] = dict(n)
    return {
        "boards": len(rows),
        "eligible": len(eligible),
        "wins": {a: sum(r[a]["winner"] == r["seat"] for r in rows) for a in ARMS},
        "buys": {a: sum(buy(r["decisions"].get(a)) for r in rows) for a in ARMS},
        "mean_capped_vp": {a: mean(min(10, r[a]["points"][r["seat"]]) for r in rows) for a in ARMS},
        "paired": paired,
        "eligible_mechanisms": mechanism,
    }


def verify(rows, slots):
    assert len(rows) == len(slots) == base.COUNT and len({r["layout"] for r in rows}) == len(rows)
    for r, s in zip(rows, slots, strict=True):
        assert all(r[k] == s[k] for k in s)
        observed = r["decisions"]["priced"]
        assert all(bool(d) == bool(observed) for d in r["decisions"].values())
        for a in ARMS:
            g = r[a]
            assert g["points"][g["winner"]] >= 10 and g["deck"] == r["stock"]["deck"]
            assert all(x == y for x, y in zip(g["rolls"], r["stock"]["rolls"]))
            if observed:
                data = r["purchases_after"][a]
                assert bool(data["purchased_face"]) == buy(r["decisions"].get(a))
                if data["site_fate"]["status"] == "exact_focal":
                    assert data["first_build_of_target"] == data["site_fate"]["turn"]
        for a, b in combinations(ARMS, 2):
            same = buy(r["decisions"].get(a)) == buy(r["decisions"].get(b))
            assert same == (r[a]["trace"] == r[b]["trace"])
            if same:
                assert r[a] == r[b]


def report(rows):
    panels = {
        k: panel([r for r in rows if k in ("all", r["field"])]) for k in ("all", *base.arena.FIELDS)
    }
    paired = panels["all"]["paired"]
    comp = paired["continuation_vs_stock"]
    gates = {
        "at_least_two_pp_over_stock": comp["delta_pp"] >= 2,
        "positive_lower_bound": comp["ci95_pp"][0] > 0,
        "nonnegative_in_both_fields": all(
            panels[k]["paired"]["continuation_vs_stock"]["delta_pp"] >= 0 for k in base.arena.FIELDS
        ),
        "matches_or_beats_both_pricers": all(
            paired["continuation_vs_" + a]["delta_pp"] >= 0 for a in ("army", "priced")
        ),
    }
    examples = {}
    for baseline in ARMS[:-1]:
        comp = paired["continuation_vs_" + baseline]
        for label in ("gained", "lost"):
            if comp[label]:
                examples[f"{baseline}_{label}"] = comp[label][0]
        changed = next(
            (r["board"] for r in rows if r[baseline]["trace"] != r["continuation"]["trace"]), None
        )
        if changed is not None:
            examples[baseline + "_first_change"] = changed
    return {"panels": panels, "gates": gates, "passed": all(gates.values()), "examples": examples}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("lock", "collect", "finalize", "score", "replay"))
    cli.add_argument("--work", type=Path)
    cli.add_argument("--workers", type=int, default=4)
    args = cli.parse_args()
    lock = HERE / "freeze.json"
    if args.mode == "lock":
        assert not lock.exists()
        base.schedule()
        candidate()()
        base.dump(lock, identity())
        return
    assert json.loads(lock.read_bytes()) == identity()
    slots = base.schedule()
    if args.mode in ("collect", "finalize") and not args.work:
        cli.error("collection requires --work")
    if args.mode == "collect":
        base.run_workers(challenger, slots, args.workers, args.work)
        return
    archive = HERE / "games.jsonl.gz"
    if args.mode == "finalize":
        raw = b"".join(base.encode(cached(slot, args.work)) + b"\n" for slot in slots)
        archive.write_bytes(gzip.compress(raw, mtime=0))
    raw = gzip.decompress(archive.read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    verify(rows, slots)
    result = {
        **report(rows),
        "journal_sha256": base.sha(raw),
        "freeze_sha256": base.sha(lock.read_bytes()),
    }
    receipt = HERE / "summary.json"
    if args.mode == "finalize":
        base.dump(receipt, result)
    else:
        assert result == json.loads(receipt.read_bytes())
    if args.mode == "replay":
        _configure_worker()
        sample = {slots[0]["board"], slots[1]["board"], *result["examples"].values()}
        for slot, want in zip(slots, rows, strict=True):
            if slot["board"] in sample:
                actors = {**base.policies(), "continuation": candidate()()}
                got = assemble(
                    slot, {name: base.original.play(slot, actor) for name, actor in actors.items()}
                )
                assert base.encode(got) == base.encode(want)
        print("Replayed all four arms on", sorted(sample), flush=True)
    print(
        json.dumps({"wins": result["panels"]["all"]["wins"], "gates": result["gates"]}), flush=True
    )


if __name__ == "__main__":
    main()
