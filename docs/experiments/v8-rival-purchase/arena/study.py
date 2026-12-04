"""Evaluate independent road and trade interventions with complete paired native histories."""

import argparse
import gzip
import json
import runpy
from collections import Counter
from pathlib import Path

import native

HERE = native.HERE
COMPARE = runpy.run_path(str(native.EXP / "v8-routes-to-ten/audit.py"))["compare"]
ARMS = ("combined", "trade_only", "road_only")
MODULES = ("rival_purchase.py", "rival_destination.py", "rival_response.py")
SCORING = frozenset(("BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"))


def identity():
    import colonist_rl.planner.rival_response as response

    module_dir = native.ROOT / "src/colonist_rl/planner"
    assert Path(response.__file__).resolve() == module_dir / "rival_response.py"
    files = [module_dir / name for name in MODULES]
    files.extend(
        HERE / name for name in ("study.py", "native.py", "PROTOCOL.md", "assignments.json")
    )
    return {
        "release": native.REV,
        "files": {str(p.relative_to(native.ROOT)): native.sha(p.read_bytes()) for p in files},
    }


def endpoint(slot, recorded, changed, board):
    end = recorded["end"]
    if changed is None:
        return None
    version = changed["version"]
    actions = [e for e in recorded["events"] if e[0] >= version and e[3] == "act"]
    site = changed.get("site")
    rival = changed.get("rival")
    chosen_rival = next(
        (
            e
            for e in actions
            if e[2] != slot["seat"] and (rival is None or e[2] == rival) and e[4]["kind"] in SCORING
        ),
        None,
    )
    result = {
        "named_rival": rival,
        "next_rival_scoring_purchase": (
            [*chosen_rival[1:3], chosen_rival[4]["kind"], chosen_rival[4]["target"]]
            if chosen_rival
            else None
        ),
    }
    if site is None:
        return result
    neighbors = {v for edge in board.edges if site in edge for v in edge}
    first = next(
        (e for e in actions if e[4]["kind"] == "BUILD_SETTLEMENT" and e[4]["target"] in neighbors),
        None,
    )
    if first is None:
        result["site"] = {"vertex": site, "by_eight": "open", "by_end": "open", "turn": end["turn"]}
    else:
        turn = first[1]
        label = ("own" if first[2] == slot["seat"] else "rival") + (
            "_exact" if first[4]["target"] == site else "_adjacent"
        )
        result["site"] = {
            "vertex": site,
            "by_eight": label if turn - changed["turn"] < 8 else "open",
            "by_end": label,
            "turn": turn,
            "seat": first[2],
            "closing_vertex": first[4]["target"],
        }
    return result


def play(task):
    from colonist_rl.planner.rival_response import RivalResponsePlanner

    slot, stock, arm = task
    actor = RivalResponsePlanner(
        trade_responses=arm != "road_only", road_decisions=arm != "trade_only"
    )
    # Native action dataclasses can contain tuples; journals use JSON arrays.
    played = json.loads(native.encode(native.native_game(slot, actor=actor)))
    assert played["end"]["deck"] == stock["end"]["deck"]
    assert all(a == b for a, b in zip(played["rolls"], stock["rolls"]))
    original, changed = stock["events"], played["events"]
    split = next((i for i, (x, y) in enumerate(zip(original, changed)) if x != y), None)
    all_changes = played["changes"]
    counts = dict(Counter(r["kind"] for r in all_changes))
    assert counts == actor.changes
    row = {**played["end"], "changes": all_changes, "counts": counts, "root": None}
    if split is None:
        assert original == changed and stock["end"] == played["end"]
    else:
        a, b = original[split], changed[split]
        assert a[:3] == b[:3] and a[2] == slot["seat"]
        assert played["end"]["trace"] != stock["end"]["trace"]
        version, turn, seat = a[:3]
        item = next((r for r in all_changes if r["version"] == version), None)
        board = native.ARENA["corrected_game"]().reset(slot["board"]).board
        query = {**(item or {}), "turn": turn, "version": version}
        row["root"] = {
            "turn": turn,
            "version": version,
            "seat": seat,
            "decisions_before_split": split,
            "prefix_sha256": native.sha(native.encode(original[:split])),
            "stock_event": a[3:],
            "selected_event": b[3:],
            "decision": item,
            "stock_after": endpoint(slot, stock, query, board),
            "selected_after": endpoint(slot, played, query, board),
        }
    return slot["board"], arm, row


def jobs(slots, stocks, arms):
    for s, r in zip(slots, stocks, strict=True):
        assert all(r[k] == v for k, v in s.items())
        assert native.sha(native.encode(r["events"])) == r["end"]["trace"]
        assert r["end"]["points"][r["end"]["winner"]] >= 10 and not r["changes"]
        for arm in arms:
            yield s, r, arm


def outcomes(rows, arm):
    roots = [r[arm]["root"] for r in rows if r[arm]["root"]]
    counts = {}
    for branch in ("stock_after", "selected_after"):
        sites = [root[branch]["site"] for root in roots if "site" in root[branch]]
        buys = [root[branch]["next_rival_scoring_purchase"] for root in roots]
        counts[branch] = {
            "named_sites": len(sites),
            "by_eight": dict(Counter(s["by_eight"] for s in sites)),
            "by_end": dict(Counter(s["by_end"] for s in sites)),
            "next_rival_scoring_kind": dict(Counter(b[2] if b else "none" for b in buys)),
        }
    counts["next_scoring_purchase_changed"] = sum(
        r["stock_after"]["next_rival_scoring_purchase"]
        != r["selected_after"]["next_rival_scoring_purchase"]
        for r in roots
    )
    return counts


def describe(rows, arms, stage):
    groups = {arm: COMPARE(rows, arm, arm) for arm in arms}
    all_games = groups["combined"]["all"]
    total = {arm: dict(sum((Counter(r[arm]["counts"]) for r in rows), Counter())) for arm in arms}
    return {
        "groups": groups,
        "total_decisions_changed": total,
        "observed_after_first_difference": {arm: outcomes(rows, arm) for arm in arms},
        "first_changed_decisions": {
            arm: dict(
                Counter(
                    (r[arm]["root"]["decision"] or {}).get("kind", "other")
                    for r in rows
                    if r[arm]["root"]
                )
            )
            for arm in arms
        },
        "advance_combined": all_games["changed_traces"] >= 4
        and all_games["gained"] - all_games["lost"] >= 2
        and all(groups["combined"][f]["delta_pp"] >= 0 for f in ("peers", "mixed")),
        "confirmation_pass": (
            all_games["interval95_pp"][0] > 0
            and all(groups["combined"][f]["delta_pp"] >= 0 for f in ("peers", "mixed"))
        )
        if stage == "confirmation"
        else None,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("freeze", "run", "check", "replay"))
    p.add_argument("--stage", choices=tuple(native.DOMAINS), default="screen")
    p.add_argument("--workers", type=int, default=5)
    args = p.parse_args()
    native.release()
    frozen = HERE / "freeze.json"
    if args.mode == "freeze":
        assert not frozen.exists()
        native.dump(frozen, identity())
        print("Frozen candidate", native.sha(frozen.read_bytes()), flush=True)
        return
    assert native.read(frozen) == identity()
    if args.stage == "confirmation":
        assert native.read(HERE / "screen-summary.json")["advance_combined"]
    slots = native.read(HERE / "assignments.json")["schedule"][args.stage]
    stocks = native.read_rows(HERE / (args.stage + "-stock.jsonl.gz"))
    arms = ARMS if args.stage == "screen" else ("combined",)
    todo = list(jobs(slots, stocks, arms))
    journal = HERE / (args.stage + "-games.jsonl.gz")
    if args.mode == "run":
        plays = native.parallel(play, todo, args.workers)
        pairs = {(b, a): obj for b, a, obj in plays}
        assert len(pairs) == len(slots) * len(arms)
        native.write_rows(
            journal,
            [
                {
                    **s,
                    "stock": base["end"],
                    **{arm: pairs[s["board"], arm] for arm in arms},
                }
                for s, base in zip(slots, stocks, strict=True)
            ],
        )
    rows = native.read_rows(journal)
    for r, s, base in zip(rows, slots, stocks, strict=True):
        assert r["stock"] == base["end"] and all(r[k] == v for k, v in s.items())
        for arm in arms:
            assert bool(r[arm]["root"]) == (r[arm]["trace"] != r["stock"]["trace"])
            assert r[arm]["counts"] == dict(Counter(e["kind"] for e in r[arm]["changes"]))
    report = describe(rows, arms, args.stage)
    report["candidate_sha256"] = native.sha(frozen.read_bytes())
    report["journal_sha256"] = native.sha(gzip.decompress(journal.read_bytes()))
    report["baseline_sha256"] = native.sha(
        gzip.decompress((HERE / (args.stage + "-stock.jsonl.gz")).read_bytes())
    )
    path = HERE / (args.stage + "-summary.json")
    if args.mode == "run":
        native.dump(path, report)
    else:
        assert report == native.read(path)
    if args.mode == "replay":
        for field in ("peers", "mixed"):
            options = [i for i, s in enumerate(slots) if s["field"] == field]
            i = max(options, key=lambda j: bool(rows[j]["combined"]["root"]))
            stock = json.loads(native.encode(native.stock(slots[i])))
            assert stock == stocks[i]
            for arm in arms:
                assert play((slots[i], stock, arm))[2] == rows[i][arm]
    print(args.stage, {a: report["groups"][a]["all"] for a in arms}, flush=True)


if __name__ == "__main__":
    main()
