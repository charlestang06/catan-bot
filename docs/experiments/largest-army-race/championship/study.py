"""Play three frozen policies after the observed championship brick-port draft."""

import argparse
import gzip
import hashlib
import importlib.util
import json
import runpy
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import cache
from pathlib import Path
from unittest.mock import patch

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1] / "waiting-cost-pricer/extended/championship"
BASE = runpy.run_path(str(PRIOR / "study.py"))
GAME, PACK = BASE["play_game"], BASE["packed"]
TAPES = range(80, 112)
ARMS = ("stock", "priced", "army")


def sha(b):
    return hashlib.sha256(b).hexdigest()


@cache
def race_class():
    spec = importlib.util.spec_from_file_location(
        "army_race_championship", HERE.parent / "candidate.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.ArmyRacePlanner


def identity():
    assert BASE["identity"]() == json.loads((PRIOR / "freeze.json").read_bytes())
    assert not set(TAPES).intersection(BASE["TAPES"])
    paths = [
        HERE / "study.py",
        HERE.parent / "candidate.py",
        HERE.parent / "PROTOCOL.md",
        PRIOR / "freeze.json",
    ]
    return {
        "tapes": list(TAPES),
        "files": {str(p.relative_to(HERE.parents[1])): sha(p.read_bytes()) for p in paths},
    }


class Recorder:
    def __init__(self, policy):
        self.policy = policy

    def __getattr__(self, name):
        return getattr(self.policy, name)

    @property
    def decisions(self):
        d = self.policy.waiting_cost_decision
        return [d] if d and d["selected"]["kind"] == "BUY_DEVELOPMENT_CARD" else []


def play(index, arm):
    actor = Recorder(
        race_class()() if arm == "army" else PlannerPolicy(waiting_cost=arm == "priced")
    )
    trace, awards = [], []
    holder = None
    face = None

    class Tape(ChanceTape):
        def step(self, driver, view, action):
            nonlocal face, holder
            turn = view.context.turn_number
            offer = asdict(view.context.offer) if view.context.offer else None
            trace.append((view.context.version, turn, view.player_id, offer, asdict(action)))
            d = actor.waiting_cost_decision
            if d and d["version"] == view.context.version and action.kind == "BUY_DEVELOPMENT_CARD":
                face = driver.env.game.state.development_listdeck[-1]
            outcome = super().step(driver, view, action)
            owners = [p for p in outcome.observation.players if p.has_largest_army]
            assert len(owners) <= 1
            after = owners[0].player_id if owners else None
            if after != holder:
                assert action.kind == "PLAY_KNIGHT_CARD" and after == view.player_id
                assert owners[0].played_knights >= 3
                awards.append(
                    {
                        "turn": turn,
                        "previous": holder,
                        "seat": after,
                        "knights": owners[0].played_knights,
                    }
                )
                holder = after
            return outcome

    with patch.dict(GAME.__globals__, {"ChanceTape": Tape, "CardFirstPlanner": lambda: actor}):
        result = GAME(index, "harbor", True)
    result.pop("intervention")
    result.update(awards=awards, terminal_holder=holder, trace=sha(PACK(trace)))
    result["first_city"] = next((t for t, k, _ in result["purchases"] if k == "BUILD_CITY"), None)
    assert bool(actor.decisions) == bool(face)
    return result, trace, actor.waiting_cost_decision, face


def collect(index):
    stock, original, stock_d, stock_face = play(index, "stock")
    assert stock_d is None and stock_face is None
    games, decisions, faces = {"stock": stock}, {}, {}
    for arm in ARMS[1:]:
        g, events, decision, face = play(index, arm)
        assert g["deck"] == stock["deck"] and g["setup"] == stock["setup"]
        assert all(a == b for a, b in zip(g["rolls"], stock["rolls"]))
        if face:
            a, b = next((a, b) for a, b in zip(original, events) if a != b)
            assert a[:4] == b[:4] and a[0] == decision["version"] and a[2] == 0
            assert (
                a[-1]["kind"] == "BUILD_SETTLEMENT"
                and a[-1]["target"] == decision["stock"]["target"]
            )
            assert b[-1]["kind"] == "BUY_DEVELOPMENT_CARD"
        else:
            assert original == events and g == stock
        games[arm], decisions[arm], faces[arm] = g, decision, face
    assert bool(decisions["priced"]) == bool(decisions["army"])
    if decisions["priced"]:
        for k in ("version", "turn", "stock"):
            assert decisions["priced"][k] == decisions["army"][k]
    if bool(faces["priced"]) == bool(faces["army"]):
        assert games["priced"] == games["army"]
    return {"tape": index, "games": games, "decisions": decisions, "first_draw": faces}


def summarize(rows):
    assert [r["tape"] for r in rows] == list(TAPES)
    out = {}
    for arm in ARMS:
        games = [r["games"][arm] for r in rows]
        assert all(g["points"][g["winner"]] >= 10 for g in games)
        out[arm] = {
            "wins": sum(g["wins"] for g in games),
            "claimed_army": sum(any(a["seat"] == 0 for a in g["awards"]) for g in games),
            "held_army_at_finish": sum(g["terminal_holder"] == 0 for g in games),
            "built_city": sum(g["first_city"] is not None for g in games),
            "reached_port": sum(g["brick_settled"] for g in games),
            "used_port": sum(g["exchanges"] > 0 for g in games),
        }
        if arm != "stock":
            eligible = [r for r in rows if r["decisions"][arm]]
            out[arm].update(
                eligible=len(eligible),
                buys=sum(bool(r["first_draw"][arm]) for r in eligible),
                offered_exact_port=sum(
                    r["decisions"][arm]["stock"]["target"] == 33 for r in eligible
                ),
                deferred_exact_port=sum(
                    r["decisions"][arm]["stock"]["target"] == 33 and bool(r["first_draw"][arm])
                    for r in eligible
                ),
                won_only=[
                    r["tape"]
                    for r in rows
                    if r["games"][arm]["wins"] and not r["games"]["stock"]["wins"]
                ],
                lost_only=[
                    r["tape"]
                    for r in rows
                    if r["games"]["stock"]["wins"] and not r["games"][arm]["wins"]
                ],
            )
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "run", "verify"))
    parser.add_argument("--workers", type=int, default=2, choices=(1, 2, 3))
    args = parser.parse_args()
    lock, archive = HERE / "freeze.json", HERE / "games.jsonl.gz"
    if args.phase == "lock":
        assert not lock.exists()
        lock.write_text(json.dumps(identity(), indent=2) + "\n")
        return
    assert json.loads(lock.read_bytes()) == identity()
    if args.phase == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for row in pool.map(collect, TAPES):
                rows.append(row)
                if len(rows) % 8 == 0:
                    print(len(rows), "completed tapes", flush=True)
        archive.write_bytes(gzip.compress(b"".join(PACK(r) + b"\n" for r in rows), mtime=0))
    raw = gzip.decompress(archive.read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    output = {"journal_sha256": sha(raw), "results": summarize(rows)}
    summary = HERE / "summary.json"
    if args.phase == "run":
        summary.write_text(json.dumps(output, indent=2) + "\n")
    else:
        assert output == json.loads(summary.read_bytes())
        _configure_worker()
        assert PACK(collect(TAPES[0])) == PACK(rows[0])
        with gzip.open(PRIOR / "games.jsonl.gz", "rt") as f:
            old = json.loads(f.readline())
        prior = old["games"]["harbor"]["stock"]
        control = play(old["index"], "stock")[0]
        for key, value in prior.items():
            assert PACK(value) == PACK(control[key]), key
    print(json.dumps(output))


if __name__ == "__main__":
    main()
