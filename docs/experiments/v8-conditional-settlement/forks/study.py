"""Compare a blind card purchase with its exact competing settlement under common futures."""

import argparse
import gzip
import json
import runpy
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict, view_from_dict
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.road_plan_value import board_production, maritime_ratios
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1] / "v8-expansion-choice"
POLICY_FILE = HERE.parent / "policy/candidate.py"
arena = runpy.run_path(str(PRIOR / "arena.py"))
choices = runpy.run_path(str(PRIOR / "card-forks/study.py"))["choices"]
encode, sha, dump = (arena[k] for k in ("encode", "sha", "dump"))
DOMAIN = 999243
FIELDS = ("peers", "mixed")
ARMS = ("settlement", "card")
SETTLE = "BUILD_SETTLEMENT"
CARD = "BUY_DEVELOPMENT_CARD"


@lru_cache(maxsize=1)
def classifier():
    return runpy.run_path(str(POLICY_FILE))["forecast"]


def identity():
    paths = [Path(__file__), HERE / "PROTOCOL.md", POLICY_FILE, PRIOR / "arena.py",
             PRIOR / "card-forks/study.py", PRIOR / "card-forks/full-games/candidate.py",
             arena["PANEL"]]
    return {
        "files": {str(p.relative_to(HERE.parents[1])): sha(p.read_bytes()) for p in paths},
        "game_sources": arena["_source_digest"](), "engine": arena["verify_engine_installation"](),
    }


def register():
    env = arena["corrected_game"]()
    layout = arena["layout"]
    old = arena["previous_layouts"]()
    prev = json.loads((PRIOR / "freeze.json").read_bytes())
    for slots in prev["stages"].values():
        old.update(s["layout"] for s in slots)
    for sub in ("card-forks/full-games", "road-opportunities"):
        old.update(s["layout"] for s in json.loads((PRIOR / sub / "freeze.json").read_bytes())["schedule"])
    old.update(layout(env.reset(997431000 + i).board) for i in range(48))
    reserved = {layout(env.reset(domain * 1000 + i).board) for domain, n in
                ((999341, 256), (999342, 512)) for i in range(n)}
    assert len(reserved) == 768
    slots = []
    for i in range(128):
        board, seat = DOMAIN * 1000 + i, i // 2 % 4
        slots.append({"board": board, "seat": seat, "field": FIELDS[i % 2],
                      "chance": arena["_key"](board, DOMAIN, seat),
                      "layout": layout(env.reset(board).board)})
    our = {s["layout"] for s in slots}
    assert len(our) == 128 and our.isdisjoint(old) and our.isdisjoint(reserved)
    stamp = HERE / "freeze.json"
    assert not stamp.exists()
    dump(stamp, {"identity": identity(), "previous_layouts": len(old),
                 "reserved_arena_layouts": len(reserved), "schedule": slots})
    print("Registered", sha(stamp.read_bytes()), flush=True)


def offer(driver, focal):
    before = driver.view
    driver.maybe_offer(focal_policy=focal)
    if before.context.version != driver.view.context.version:
        assert arena["validate_trade_offer"](driver.view.context.offer, before, before.context)
    return driver.view


def terminal(driver, step):
    scores = [driver.env.observe(p).own_victory_points for p in range(4)]
    assert step.terminated and not step.truncated and step.winner in range(4)
    assert scores == list(driver.env._actual_vp()) and scores[step.winner] >= 10
    return {"winner": step.winner, "points": scores}


def can_fund(view):
    cost = PUBLIC_BUILD_COSTS[SETTLE]
    balance = tuple(n - c for n, c in zip(view.hand, cost, strict=True))
    missing = [max(0, -v) for v in balance]
    if not any(missing):
        return True
    if view.bank is not None and any(v > bank for v, bank in zip(missing, view.bank, strict=True)):
        return False
    ratios = maritime_ratios(board_production(view.board).ports,
                            (b.vertex for b in view.buildings if b.owner == view.player_id))
    return sum(max(0, v) // ratio for v, ratio in zip(balance, ratios, strict=True)) >= sum(missing)


def continuation(driver, focal, seed, purchase, target):
    driver, focal = deepcopy((driver, focal))
    tape = arena["ChanceTape"](seed, driver, reuse_observations=True)
    deck = sha(encode(driver.env.game.state.development_listdeck))
    neighbors = set(board_production(driver.view.board).edges_by_neighbor[target])
    start = driver.view.context.turn_number
    card_arm = purchase.kind == CARD
    funded = site = None
    for step in range(5000):
        v = offer(driver, focal) if step else driver.view
        if not step:
            move = next(a for a in v.legal_actions if a == purchase)
        elif v.player_id == driver.learner:
            if (card_arm and funded is None and v.context.kind == "PLAY_TURN"
                and v.context.turn_owner == v.player_id and v.context.has_rolled
                and not v.context.free_roads and v.context.offer is None
                and v.context.turn_number <= start + 8 and can_fund(v)):
                funded = v.context.turn_number
            move = focal.act(v)
        else:
            move = driver.opponent_action()
        if move.kind == SETTLE and site is None:
            exact = move.target == target
            if exact or move.target in neighbors:
                own = v.player_id == driver.learner
                site = {"status": ("exact_" if exact else "adjacent_") + ("focal" if own else "rival"),
                        "vertex": move.target, "seat": v.player_id, "turn": v.context.turn_number}
        assert any(a is move for a in v.legal_actions)
        result = tape.step(driver, v, move)
        if result.terminated or result.truncated:
            return {**terminal(driver, result), "turn": v.context.turn_number,
                    "funded_by_turn": funded, "site": site, "deck": deck, "rolls": tape.rolls}
    raise ValueError("Unresolved continuation")


def collect(slot):
    board, seat = slot["board"], slot["seat"]
    driver = arena["new_match"](board, seat, "heuristics")
    assert arena["layout"](driver.view.board) == slot["layout"] and driver.planner_trade_timing == "single"
    focal = PlannerPolicy()
    assert focal.identity == "public-planner-v8" and focal.trade_identity.endswith("road-dev-v1")
    roles = ["v8"] * 3 if slot["field"] == "peers" else ["v8", "ore_wheat_sheep", "port"]
    shift = (board + seat) % 3
    for offset, role in enumerate(roles[shift:] + roles[:shift], 1):
        driver.policies[(seat + offset) % 4] = (PlannerPolicy() if role == "v8"
                                               else arena["Specialist"](role, slot["chance"]))
    tape = arena["ChanceTape"](slot["chance"], driver, reuse_observations=True)
    prefix = []
    for _ in range(5000):
        before = driver.view
        v = offer(driver, focal)
        if v.context.version != before.context.version:
            prefix.append(["offer", before.context.version, asdict(v.context.offer)])
        if v.player_id == seat:
            old_target = focal.destination_plan.target
            move = focal.act(v)
            pair = choices(v, move, old_target) if move.kind == SETTLE else None
            if (pair is not None and focal._finisher.certified_action is not move
                and immediate_win_action(v) is not move):
                settle, card = pair
                assert settle is move and any(a is card for a in v.legal_actions)
                decision = classifier()(v, settle.target)
                results = []
                for i in range(8):
                    seed = arena["_key"](DOMAIN, board, seat, i, 1)
                    a = continuation(driver, focal, seed, settle, settle.target)
                    b = continuation(driver, focal, seed, card, settle.target)
                    results.append({"seed": seed, "settlement": a, "card": b})
                return {**slot, "observation": observation_to_dict(v), "forecast": decision,
                        "prefix": sha(encode(prefix)), "previous_target": old_target,
                        "funded_choice": focal._economy.committed_action is move,
                        "target": settle.target, "futures": results}
        else:
            move = driver.opponent_action()
        assert any(a is move for a in v.legal_actions)
        prefix.append(["act", v.context.version, v.player_id, asdict(move)])
        result = tape.step(driver, v, move)
        if result.terminated or result.truncated:
            return {**slot, "futures": [], "prefix": sha(encode(prefix)), **terminal(driver, result)}
    raise ValueError("Unresolved stock game")


def validate(rows, slots):
    for row, slot in zip(rows, slots, strict=True):
        assert all(row[k] == v for k, v in slot.items())
        if not row["futures"]:
            assert row["points"][row["winner"]] >= 10
            continue
        seat, target = row["seat"], row["target"]
        v = view_from_dict(row["observation"])
        first = next(a for a in v.legal_actions if a.kind == SETTLE and a.target == target)
        assert choices(v, first, row["previous_target"]) and v.player_id == seat
        assert classifier()(v, target) == row["forecast"]
        assert len(row["futures"]) == 8
        for i, f in enumerate(row["futures"]):
            assert f["seed"] == arena["_key"](DOMAIN, row["board"], seat, i, 1)
            a, b = [f[arm] for arm in ARMS]
            assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
            assert a["site"] == {"status": "exact_focal", "turn": v.context.turn_number,
                                 "seat": seat, "vertex": target}
            for g in (a, b):
                assert g["points"][g["winner"]] >= 10


def outcomes(row):
    d = row["forecast"]
    v = view_from_dict(row["observation"])
    start = v.context.turn_number
    n = len(row["futures"])
    counts = Counter()
    fates = Counter()
    for f in row["futures"]:
        a, b = [f[arm]["winner"] == row["seat"] for arm in ARMS]
        counts["settlement_wins"] += a
        counts["card_wins"] += b
        counts["card_only_wins"] += b and not a
        counts["settlement_only_wins"] += a and not b
        g = f["card"]
        site = g["site"]
        fates[site["status"] if site else "open"] += 1
        for k in (1, 2):
            deadline = start + 4 * k
            bought = site is not None and site["turn"] <= deadline
            counts[f"funded_by_{k}"] += g["funded_by_turn"] is not None and g["funded_by_turn"] <= deadline
            counts[f"acquired_by_{k}"] += bool(bought and site["status"] == "exact_focal")
            counts[f"rival_closed_by_{k}"] += bool(bought and site["status"].endswith("rival"))
            counts[f"ended_before_{k}"] += g["turn"] < deadline
    return {"board": row["board"], "seat": row["seat"], "field": row["field"],
            "turn": start, "target": row["target"], "hand": list(v.hand), "prior": row["previous_target"],
            "forecast": d, "pairs": n, "counts": dict(counts), "site_fates": dict(fates)}


def bootstrap(values, rng):
    return rng.choice(values, (20000, len(values))).mean(axis=1)


def interval(vals):
    return np.quantile(vals, [0.025, 0.975]).tolist()


def summarize(roots):
    data = {}
    rng = np.random.default_rng(999243903)
    splits = {"all": roots, "accepted": [r for r in roots if r["forecast"]["accept"]],
              "rejected": [r for r in roots if not r["forecast"]["accept"]],
              **{f: [r for r in roots if r["field"] == f] for f in FIELDS}}
    for label, group in splits.items():
        if not group:
            data[label] = {"boards": 0}
            continue
        n = sum(r["pairs"] for r in group)
        counts, fates = Counter(), Counter()
        differences = []
        for r in group:
            c = r["counts"]
            counts.update(c)
            fates.update(r["site_fates"])
            differences.append((c["card_wins"] - c["settlement_wins"]) / r["pairs"])
        data[label] = {"boards": len(group), "pairs": n, **counts, "site_fates": dict(fates),
                       "card_minus_settle_pp": 100 * float(np.mean(differences)),
                       "board_ci95_pp": interval(100 * bootstrap(differences, rng)),
                       **{f"forecast_pay_{k}": float(np.mean([r["forecast"][field] / r["forecast"]["paths"]
                         for r in group])) for k, field in ((1, "pay_by_one"), (2, "pay_by_two"))}}
    if roots:
        diffs = np.asarray([(r["counts"]["card_wins"] - r["counts"]["settlement_wins"]) / r["pairs"]
                           for r in roots])
        accepted = np.asarray([r["forecast"]["accept"] for r in roots], dtype=bool)
        for name, values in (("selective_minus_settle", diffs * accepted),
                             ("selective_minus_card", -diffs * ~accepted)):
            data[name] = {"delta_pp": 100 * float(values.mean()), "board_ci95_pp": interval(100 * bootstrap(values, rng))}
        if accepted.any() and not accepted.all():
            data["accepted_minus_rejected_card_effect"] = {
                "delta_pp": 100 * float(diffs[accepted].mean() - diffs[~accepted].mean()),
                "board_ci95_pp": interval(100 * (bootstrap(diffs[accepted], rng) - bootstrap(diffs[~accepted], rng)))}
    examples = {}
    for r in roots:
        c = r["counts"]
        direction = int(np.sign(c["card_wins"] - c["settlement_wins"]))
        key = (bool(r["forecast"]["accept"]), direction)
        label = {(True, 1): "accepted_card_gain", (True, -1): "accepted_card_loss",
                 (False, 1): "rejected_card_gain"}.get(key)
        if label:
            examples.setdefault(label, r["board"])
    return {"screened": 128, "enrolled": len(roots), "groups": data, "examples": examples,
            "by_board": roots}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "run", "score", "replay"))
    parser.add_argument("--workers", default=3, type=int, choices=range(1, 4))
    args = parser.parse_args()
    if args.phase == "lock":
        register()
        return
    freeze = HERE / "freeze.json"
    lock = json.loads(freeze.read_bytes())
    assert lock["identity"] == identity()
    slots = lock["schedule"]
    journal = HERE / "boards.jsonl.gz"
    if args.phase == "run":
        with _single_thread_environment(), ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool:
            rows = list(pool.map(collect, slots))
        validate(rows, slots)
        journal.write_bytes(gzip.compress(b"".join(encode(r) + b"\n" for r in rows), mtime=0))
    raw = gzip.decompress(journal.read_bytes())
    rows = [json.loads(line) for line in raw.splitlines()]
    validate(rows, slots)
    roots = [outcomes(r) for r in rows if r["futures"]]
    summary = {"journal_sha256": sha(raw), "freeze_sha256": sha(freeze.read_bytes()), **summarize(roots)}
    output = HERE / "summary.json"
    if args.phase == "run":
        dump(output, summary)
    else:
        assert summary == json.loads(output.read_bytes())
    if args.phase == "replay":
        _configure_worker()
        played = set()
        for row, slot in zip(rows, slots, strict=True):
            field = slot["field"]
            if row["futures"] and field not in played:
                assert encode(collect(slot)) == encode(row)
                played.add(field)
        print("Reproduced all matched futures on the first enrolled board in", sorted(played))
    print(json.dumps({k: v for k, v in summary.items() if k != "by_board"}))


if __name__ == "__main__":
    main()
