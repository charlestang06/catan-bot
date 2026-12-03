"""Fresh decision forks with measured site production and maritime discounts."""

import argparse
import gzip
import hashlib
import importlib.util
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import RESOURCES
from colonist_rl.planner.road_plan_value import board_production, maritime_ratios
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[1]
ROOT = STUDIES.parents[1]
PREVIOUS = STUDIES / "v8-conditional-settlement"
DOMAIN = 997781
N_BOARDS = 96


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


parent = load(PREVIOUS / "forks/study.py", "settlement_card_forks")
receipts = load(PREVIOUS / "forks/cost-of-waiting/study.py", "settlement_payouts")
integrated_arena = load(HERE.parent / "arena/run.py", "waiting_cost_arena")
original_tape = parent.arena["ChanceTape"]
original_continuation = parent.continuation
encode, sha, dump = parent.encode, parent.sha, parent.dump


def identities():
    sources = [
        HERE / "study.py",
        HERE / "PROTOCOL.md",
        HERE.parent / "arena/run.py",
        PREVIOUS / "forks/study.py",
        PREVIOUS / "forks/cost-of-waiting/study.py",
        PREVIOUS / "policy/candidate.py",
        parent.PRIOR / "arena.py",
        parent.PRIOR / "card-forks/study.py",
        parent.arena["PANEL"],
    ]
    return {
        "study_files": {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in sources},
        "game_sources": integrated_arena.runtime_files(sources),
        "environment_lock": sha((ROOT / "uv.lock").read_bytes()),
        "engine": parent.arena["verify_engine_installation"](),
    }


def lock():
    path = HERE / "freeze.json"
    assert not path.exists()
    env = parent.arena["corrected_game"]()
    layout = parent.arena["layout"]
    historical = parent.arena["previous_layouts"]()
    for source, field in (
        (parent.PRIOR / "freeze.json", "stages"),
        (PREVIOUS / "arena/freeze.json", "stages"),
    ):
        for stage in json.loads(source.read_bytes())[field].values():
            historical.update(s["layout"] for s in stage)
    for directory in (
        PREVIOUS / "forks",
        parent.PRIOR / "road-opportunities",
        parent.PRIOR / "card-forks/full-games",
    ):
        historical.update(
            s["layout"] for s in json.loads((directory / "freeze.json").read_bytes())["schedule"]
        )
    historical.update(layout(env.reset(997431000 + i).board) for i in range(48))
    reserved = {
        layout(env.reset(d * 1000 + i).board)
        for d, n in ((997783, 128), (997784, 384))
        for i in range(n)
    }
    slots = []
    for i in range(N_BOARDS):
        board, seat = DOMAIN * 1000 + i, i // 2 % 4
        slots.append(
            {
                "board": board,
                "field": parent.FIELDS[i % 2],
                "seat": seat,
                "chance": parent.arena["_key"](board, DOMAIN, seat),
                "layout": layout(env.reset(board).board),
            }
        )
    layouts = {r["layout"] for r in slots}
    assert (
        len(layouts) == N_BOARDS
        and layouts.isdisjoint(historical | reserved)
        and len(reserved) == 512
    )
    dump(
        path,
        {
            "identity": identities(),
            "schedule": slots,
            "previous": len(historical),
            "arena": len(reserved),
        },
    )
    print("Locked", sha(path.read_bytes()))


def price(view, target):
    from colonist_rl.planner.waiting_cost import price_waiting_cost

    predicted = price_waiting_cost(view, target)
    return json.loads(encode(asdict(predicted))) if predicted is not None else None


def continuation(driver, focal, seed, purchase, target):
    settlement = purchase.kind == parent.SETTLE
    start = driver.view.context.turn_number
    seat = driver.learner
    production, exchanges = [], []
    drawn_card = []

    class ObservedTape(original_tape):
        def step(self, branch, view, act):
            turn = view.context.turn_number
            track = settlement and turn <= start + 8
            roll = track and act.kind == "ROLL"
            if roll:
                bank = tuple(branch.env.game.state.resource_freqdeck)
                before = [branch.env._hand(i) for i in range(4)]
            if track and view.player_id == seat and act.kind == "MARITIME_TRADE":
                owned = {b.vertex for b in view.buildings if b.owner == seat}
                assert target in owned
                ports = board_production(view.board).ports
                rates = maritime_ratios(ports, owned)
                other_rates = maritime_ratios(ports, owned - {target})
                resource = next(i for i, n in enumerate(act.give) if n)
                saved = int(other_rates[resource] - rates[resource])
                if saved:
                    assert act.give[resource] == rates[resource] and saved > 0
                    exchanges.append(
                        {"turn": turn, "resource": RESOURCES[resource], "cards_saved": saved}
                    )
            first_card = not settlement and not drawn_card
            if first_card:
                assert act == purchase and view.player_id == seat
                pre_draw = tuple(branch.env.game.state.development_listdeck)
            step = super().step(branch, view, act)
            if first_card:
                assert tuple(branch.env.game.state.development_listdeck) == pre_draw[:-1]
                drawn_card.append(pre_draw[-1])
            if roll:
                roll_turn, number = self.rolls[-1]
                assert roll_turn == turn
                after = [branch.env._hand(i) for i in range(4)]
                result = receipts.payout(view, number, target, bank, before, after)
                if result["paid"]:
                    production.append({"turn": turn, "paid": result["paid"]})
            return step

    with patch.dict(parent.arena, {"ChanceTape": ObservedTape}):
        out = original_continuation(driver, focal, seed, purchase, target)
    if settlement:
        out.update(site_income=production, port_exchanges=exchanges)
    else:
        (out["card_drawn"],) = drawn_card
    return out


def collect(slot):
    with patch.object(parent, "DOMAIN", DOMAIN), patch.object(parent, "continuation", continuation):
        row = parent.collect(slot)
    if row["futures"]:
        row["price"] = price(view_from_dict(row["observation"]), row["target"])
    return row


def summarize(rows):
    points = []
    for r in rows:
        if not r["futures"]:
            continue
        view = view_from_dict(r["observation"])
        start, target, seat = view.context.turn_number, r["target"], r["seat"]
        pred = price(view, target)
        assert pred == r["price"] and len(r["futures"]) == 8
        accepted = bool(pred and pred["buy_card"])
        funds, deals, exact, stock_wins, card_wins = np.zeros(5, dtype=int), 0, 0, 0, 0
        for i, future in enumerate(r["futures"]):
            assert future["seed"] == parent.arena["_key"](DOMAIN, r["board"], seat, i, 1)
            a, b = future["settlement"], future["card"]
            assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
            assert a["site"] == {
                "status": "exact_focal",
                "turn": start,
                "seat": seat,
                "vertex": target,
            }
            for g in (a, b):
                assert g["points"][g["winner"]] >= 10
            stock_wins += a["winner"] == seat
            card_wins += b["winner"] == seat
            site = b["site"]
            arrived = site["turn"] if site and site["status"] == "exact_focal" else None
            exact += arrived is not None and arrived <= start + 8
            stop = min(
                a["turn"], b["turn"], start + 8, arrived if arrived is not None else start + 8
            )
            common_rolls = {turn for turn, _ in b["rolls"]}
            for payment in a["site_income"]:
                if payment["turn"] <= stop and payment["turn"] in common_rolls:
                    funds += [payment["paid"].get(k, 0) for k in RESOURCES]
            for deal in a["port_exchanges"]:
                if deal["turn"] <= stop and deal["turn"] not in (arrived, a["turn"], b["turn"]):
                    deals += deal["cards_saved"]
        points.append(
            {
                "board": r["board"],
                "seat": seat,
                "turn": start,
                "site": target,
                "field": r["field"],
                "priced": pred is not None,
                "choose_card": accepted,
                "safety_card": r["forecast"]["accept"],
                "stock_wins": stock_wins,
                "card_wins": card_wins,
                "acquired_by_two": exact,
                "earned_resources": funds.tolist(),
                "discount_cards_saved": deals,
                "forecast_resources": pred["lost_site_income"] if pred else None,
                "forecast_recovery": pred["recovery_by_two"] if pred else None,
                "price_margin": pred["margin"] if pred else None,
            }
        )
    groups = {}
    for label, items in (
        ("all", points),
        ("priced_card", [p for p in points if p["choose_card"]]),
        ("kept_settlement", [p for p in points if not p["choose_card"]]),
    ):
        group = {"boards": len(items), "futures": 8 * len(items)}
        if items:
            for key in ("stock_wins", "card_wins", "acquired_by_two", "discount_cards_saved"):
                group[key] = sum(p[key] for p in items)
            group["earned_resources"] = np.sum(
                [p["earned_resources"] for p in items], axis=0
            ).tolist()
            priced = [p for p in items if p["priced"]]
            if priced:
                group["forecast_resources_per_decision"] = np.mean(
                    [p["forecast_resources"] for p in priced], axis=0
                ).tolist()
                group["realized_resources_per_decision"] = (
                    np.mean([p["earned_resources"] for p in priced], axis=0) / 8
                ).tolist()
                group["forecast_recovery_by_two"] = float(
                    np.mean([p["forecast_recovery"] for p in priced])
                )
                group["observed_recovery_by_two"] = sum(p["acquired_by_two"] for p in priced) / (
                    8 * len(priced)
                )
            for comparator in ("stock", "safety", "forced_card"):
                deltas = []
                for p in items:
                    diff = (p["card_wins"] - p["stock_wins"]) / 8
                    baseline = (
                        p["safety_card"] if comparator == "safety" else comparator == "forced_card"
                    )
                    deltas.append((int(p["choose_card"]) - int(baseline)) * diff)
                rng = np.random.default_rng(997781903)
                draws = rng.choice(deltas, (20000, len(deltas))).mean(axis=1)
                group["priced_minus_" + comparator + "_pp"] = [
                    float(100 * np.mean(deltas)),
                    *(np.quantile(100 * draws, [0.025, 0.975]).tolist()),
                ]
            group["forced_card_minus_settle_pp"] = (
                100 * (group["card_wins"] - group["stock_wins"]) / group["futures"]
            )
        groups[label] = group
    return {"starts": len(rows), "groups": groups, "positions": points}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "run", "score", "replay"))
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    args = parser.parse_args()
    if args.phase == "lock":
        return lock()
    locked = json.loads((HERE / "freeze.json").read_bytes())
    assert locked["identity"] == identities()
    slots = locked["schedule"]
    journal = HERE / "games.jsonl.gz"
    if args.phase == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for index, row in enumerate(pool.map(collect, slots), 1):
                rows.append(row)
                if index % 24 == 0:
                    print(index, "of", N_BOARDS, "boards", flush=True)
        journal.write_bytes(gzip.compress(b"".join(encode(row) + b"\n" for row in rows), mtime=0))
    raw = gzip.decompress(journal.read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    for row, slot in zip(rows, slots, strict=True):
        assert all(row[k] == v for k, v in slot.items())
    summary = {"journal_sha256": hashlib.sha256(raw).hexdigest(), **summarize(rows)}
    result_file = HERE / "summary.json"
    if args.phase == "run":
        dump(result_file, summary)
    else:
        assert summary == json.loads(result_file.read_bytes())
    if args.phase == "replay":
        _configure_worker()
        original, slot = next((r, s) for r, s in zip(rows, slots, strict=True) if r["futures"])
        assert encode(collect(slot)) == encode(original)
    print(json.dumps(summary["groups"]))


if __name__ == "__main__":
    main()
