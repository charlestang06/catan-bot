"""Matched single-decision intervention, with one public origin and identical learned suffixes."""
import argparse
from collections import Counter
from dataclasses import asdict
from itertools import combinations
import gzip
import hashlib
import json
from pathlib import Path
import sys
from time import monotonic

import numpy as np

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
GAMEPLAY = STUDY / "gameplay"
sys.path.insert(0, str(GAMEPLAY))
from freeze import REPO, digest
import reference
from trial import Table, PAID, offer_dict, terms
from candidate import ranked_offers
from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.planner.goal_trade import propose_goal_trade
from colonist_rl.simulator import corrected_game
from continuations import Chance, check_choice, clear_and_verify, encode, identity, layout_hash, offer_window, seed

PROTOCOL = STUDY / "diagnostic-protocol.json"
PLAN = json.loads(PROTOCOL.read_bytes())["single_offer_intervention"]
CACHE = REPO / "runs/trade-build-value/intervention"
ARMS = ("learned", "full", "abstain")


def sha(value):
    return hashlib.sha256(encode(value)).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2) + "\n")
    temp.replace(path)


def write_gzip(path, rows):
    content = b"".join(encode(row) + b"\n" for row in rows)
    temp = path.with_suffix(".tmp")
    temp.write_bytes(gzip.compress(content, mtime=0))
    temp.replace(path)


def manifest():
    baseline = identity()
    assert baseline == reference.BOARDS["baseline"]
    out, existing_layouts = {}, {r["layout"] for r in reference.BOARDS["boards"].values()}
    for i in range(32):
        board = 198967000 + i
        layout = layout_hash(corrected_game().reset(board).board)
        assert layout not in existing_layouts and str(board) not in reference.BOARDS["boards"]
        existing_layouts.add(layout)
        seats = ((i // 2) % 4, (i // 2 + 1) % 4)
        roles = ["planner"] * 3 if i % 2 == 0 else ["planner", "ore_wheat_sheep", "port"]
        slots = []
        for seat in seats:
            rotate = (board + seat) % 3
            slots.append({"seat": seat, "clockwise": roles[rotate:] + roles[:rotate],
                          "chance": seed(PLAN["chance_namespace"], board, seat, "prefix"),
                          "future_tapes": [seed(PLAN["chance_namespace"], board, seat, "future", j)
                                           for j in range(4)]})
        out[str(board)] = {"layout": layout, "slots": slots}
    return {"protocol_sha256": digest(PROTOCOL), "runner_sha256": digest(Path(__file__)),
            "trial_sha256": digest(GAMEPLAY/"trial.py"), "candidate_sha256": digest(STUDY/"candidate.py"),
            "forecast_sha256": digest(STUDY/"forecast.py"), "main_lock": digest(GAMEPLAY/"inference-lock.json"),
            "baseline": baseline, "boards": out}


def legal_menu(view, table):
    ranks = {}
    for name in ("learned", "full"):
        ranked = ranked_offers(view, name, tracker=table.active[name].forecast_tracker)
        ranks[name] = [dict(offer=offer_dict(row["offer"]), score=row["score"]) for row in ranked]
    assert {sha(x["offer"]) for x in ranks["learned"]} == {sha(x["offer"]) for x in ranks["full"]}
    return ranks


def initial_view(table):
    view = clear_and_verify(table.env)
    assert view.player_id == table.seat and (view.context.turn_number, table.seat) in table.seen
    assert offer_window(view) and table.pending is None
    return view


def drive(table, *, select_root):
    while True:
        view = table.env.observe()
        actor = view.player_id
        turn = view.context.turn_number
        if actor == table.seat:
            for policy in table.active.values():
                policy.forecast_tracker.observe(view)
        if offer_window(view) and (turn, actor) not in table.seen:
            table.seen.add((turn, actor))
            if actor == table.seat:
                offers, incumbent, prefix = table.focal_window(view)
                if select_root and terms(offers["learned"]) != terms(offers["full"]):
                    assert incumbent is None and all(offers.values())
                    assert initial_view(table) == view
                    return offers, prefix, None
                offer = offers["learned"]
            else:
                incumbent, prefix = None, None
                offer = (propose_goal_trade(view) if actor in table.specialists
                         else table.ordinary[actor].propose(view))
            if offer is not None:
                table.dispatch(view, check_choice(view, offer), incumbent, prefix)
                continue
        result = table.play_action(view)
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated and result.winner is not None
            assert len(table.setup) == 16
            return None, None, result


def origin(board, slot):
    table = Table(board, slot, ("learned", "full"))
    offers, prefix, terminal = drive(table, select_root=True)
    record = dict(board=board, seat=slot["seat"], chance=slot["chance"], lineup=slot["clockwise"],
                  layout=reference.BOARDS["boards"][str(board)]["layout"], windows=table.eligible,
                  trace=table.history.hexdigest(), qualified=terminal is None)
    if terminal:
        record["terminal_winner"] = terminal.winner
    else:
        view = initial_view(table)
        ranks = legal_menu(view, table)
        for name in ("learned", "full"):
            assert ranks[name][0]["offer"] == offer_dict(offers[name])
        record.update(view=observation_to_dict(view), view_sha256=sha(asdict(view)), prefix=prefix,
                      turn=view.context.turn_number, hand=view.hand,
                      offers={k:offer_dict(v) for k,v in offers.items()}, fallback_rankings=ranks)
    return record, table, offers, prefix


class InterventionTape(Chance):
    def __init__(self, env, tape_seed, seat, turn):
        remaining = Counter(env.game.state.development_listdeck)
        super().__init__(env, tape_seed)
        assert remaining == Counter(env.game.state.development_listdeck)
        self.seat = seat
        self.root_turn = turn
        self.root_spend = None

    def step(self, env, view, action):
        if (view.player_id == self.seat and view.context.turn_number == self.root_turn
                and self.root_spend is None and action.kind in PAID and not view.context.free_roads):
            self.root_spend = {"kind": action.kind, "target": action.target}
        return super().step(env, view, action)


def continuation(table, record, offers, prefix, tape_seed, arm):
    child = table.fork()
    # All three players have the same warmed learned suffix at this branch's root.
    child.active = {"learned": child.active["learned"]}
    view = initial_view(child)
    assert sha(asdict(view)) == record["view_sha256"] and child.history.hexdigest() == record["trace"]
    child.tape = InterventionTape(child.env, tape_seed, child.seat, record["turn"])
    child.slot = {**child.slot, "chance": tape_seed}
    assert initial_view(child) == view
    index = len(child.offers)
    if arm != "abstain":
        child.dispatch(view, check_choice(view, offers[arm]), incumbent=None, prefix=prefix)
    _, _, terminal = drive(child, select_root=False)
    root_offer = child.offers[index] if arm != "abstain" else None
    if root_offer:
        assert root_offer["turn"] == record["turn"] and root_offer["trace_before"] == record["trace"]
    return {"won": terminal.winner == child.seat, "winner": terminal.winner,
            "end_turn": child.env.observe().context.turn_number, "trace": child.history.hexdigest(),
            "accepted": root_offer["accepted"] if root_offer else None, "first_paid": child.tape.root_spend,
            "newly_legal": root_offer["newly_legal"] if root_offer else None,
            "rolls": child.tape.rolls}


def run_case(board, slot, expected):
    record, table, offers, prefix = origin(board, slot)
    assert sha(record) == sha(expected) and record["qualified"]
    trials = []
    for tape_seed in slot["future_tapes"]:
        results = {a: continuation(table, record, offers, prefix, tape_seed, a) for a in ARMS}
        roll_dicts = {arm:dict(r.pop("rolls")) for arm,r in results.items()}
        counts = {}
        for a,b in combinations(ARMS, 2):
            left,right = roll_dicts[a], roll_dicts[b]
            turns = sorted(left.keys() & right.keys())
            assert [left[t] for t in turns] == [right[t] for t in turns]
            counts[f"{a}_{b}"] = len(turns)
        trials.append({"tape": tape_seed, "common_dice_checked": counts, "arms": results})
    return {"board":board,"seat":slot["seat"],"root_sha256":sha(record),"tapes":trials}


def summarize(cases, roots):
    grouped = sorted({r["board"] for r in cases})
    assert len(cases) == sum(r["qualified"] for r in roots)
    results = {"considered":len(roots), "qualifying_roots":len(cases), "qualifying_boards":len(grouped),
               "by_pool":{},"arms":{},"contrasts":{}}
    for pool, parity in [("three_v5",0),("mixed",1)]:
        sub = [r for r in roots if r["board"] % 2 == parity]
        results["by_pool"][pool] = [sum(r["qualified"] for r in sub),len(sub)]
    for name in ARMS:
        rows = [t["arms"][name] for r in cases for t in r["tapes"]]
        results["arms"][name] = {
            "games":len(rows), "wins":sum(r["won"] for r in rows),
            "accepts":sum(r["accepted"] is True for r in rows) if name != "abstain" else None,
            "first_paid":dict(Counter(r["first_paid"]["kind"] if r["first_paid"] else "none" for r in rows)),
        }
    for a,b in [("full","learned"),("full","abstain"),("learned","abstain")]:
        by_board = []
        discordance = Counter()
        for board in grouped:
            deltas = []
            for row in cases:
                if row["board"] == board:
                    for tape in row["tapes"]:
                        left, right = (tape["arms"][n]["won"] for n in (a,b))
                        deltas.append(int(left)-int(right))
                        discordance["both" if left and right else a if left else b if right else "neither"] += 1
            by_board.append((sum(deltas),len(deltas)))
        by_board = np.asarray(by_board)
        rng = np.random.default_rng(PLAN["bootstrap_seed"])
        sample = rng.integers(0,len(grouped),(20000,len(grouped)))
        sums = by_board[sample].sum(axis=1)
        results["contrasts"][f"{a}_minus_{b}"] = {
            "difference":by_board[:,0].sum()/by_board[:,1].sum(),
            "whole_board_ci95":np.quantile(sums[:,0]/sums[:,1], [.025,.975]).tolist(),
            "wins_by_pair":dict(discordance),
        }
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("freeze", "roots", "run", "verify"))
    command = parser.parse_args().command
    plan = manifest()
    frozen = HERE / "manifest.json"
    if command == "freeze" and not frozen.exists():
        write_json(frozen, plan)
    assert frozen.exists() and json.loads(frozen.read_bytes()) == plan
    if command == "freeze":
        return
    # Private process-local table specifications, never modifying the primary experiment files.
    reference.BOARDS["boards"].update(plan["boards"])
    jobs = [(int(b), s) for b, spec in plan["boards"].items() for s in spec["slots"]]
    roots_path, cases_path = HERE/"roots.jsonl.gz", HERE/"cases.jsonl.gz"
    if command == "roots":
        records = [origin(b,s)[0] for b,s in jobs]
        write_gzip(roots_path, records)
        print(f"{sum(r['qualified'] for r in records)} qualifying roots / {len(records)} assignments",flush=True)
        return
    with gzip.open(roots_path, "rt") as f:
        roots = list(map(json.loads,f))
    assert [(r["board"],r["seat"]) for r in roots] == [(b,s["seat"]) for b,s in jobs]
    if command == "run":
        cases = []
        started = monotonic()
        key = digest(frozen)
        for (board,slot), root in zip(jobs,roots,strict=True):
            if not root["qualified"]:
                continue
            path = CACHE/key/f"{board}-{slot['seat']}.json"
            if not path.exists():
                write_json(path, run_case(board,slot,root))
            row = json.loads(path.read_bytes())
            assert row["root_sha256"] == sha(root) and [t["tape"] for t in row["tapes"]] == slot["future_tapes"]
            cases.append(row)
            if len(cases) == 1 or len(cases) % 8 == 0:
                print(len(cases),"roots complete",round(monotonic()-started,1),"seconds",flush=True)
        write_gzip(cases_path, cases)
        write_json(HERE/"summary.json", summarize(cases,roots))
    else:
        with gzip.open(cases_path, "rt") as f:
            cases = list(map(json.loads,f))
        assert [(r["board"],r["seat"]) for r in cases] == [(r["board"],r["seat"]) for r in roots if r["qualified"]]
        assert summarize(cases,roots) == json.loads((HERE/"summary.json").read_bytes())
        index = next(i for i,r in enumerate(roots) if r["qualified"])
        board, slot = jobs[index]
        assert sha(run_case(board,slot,roots[index])) == sha(cases[0])
        print("Verified stored statistics and repeated 12 complete continuations of first root",flush=True)


if __name__ == "__main__":
    main()
