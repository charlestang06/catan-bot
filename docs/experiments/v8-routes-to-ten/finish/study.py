"""Compare three endgame policies on shared stock prefixes and complete native games."""

import argparse
import gzip
import json
import runpy
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from types import ModuleType
from unittest.mock import patch

from cards import HERE, KNIGHT, OLD, PLENTY, already_winning, card_choices, enhanced, prior_proof

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

ARENA = OLD["ARENA"]
BASE = "1b6089fc1e83c3ed440fefee145a60e9a025bbeb"
PANEL = runpy.run_path(str(HERE.parents[1] / "v8-strategic-continuations/panel.py"))
ARCHIVE = OLD["PRIOR"]["archived"]
SLOT = ("board", "seat", "field", "layout", "chance")
ARMS = ("previous", "extended")


def inspect(policy, view, stock, old_needed, new_needed):
    choices = card_choices(view)
    if not choices:
        return {}
    if new_needed:
        policy.counts["eligible"] += 1
        for kind in {a.kind for a in choices}:
            policy.counts[kind] += 1
    prior_eligible = any(a.kind == PLENTY for a in choices) and OLD["eligible"](view)
    if old_needed and prior_eligible:
        policy.counts["previous_eligible"] += 1
    if already_winning(view, stock, policy._finisher):
        if new_needed:
            policy.counts["protected"] += 1
        return {}
    old = prior_proof(view, stock) if prior_eligible else None
    new = old or (enhanced(view, choices, stock) if new_needed else None)
    return {name: p for name, p in zip(ARMS, (old, new), strict=True) if p}


class Probe(PlannerPolicy):
    def __init__(self, mode):
        super().__init__()
        self.mode = mode
        self.counts = Counter()
        self.roots = {}
        self.pending = ()
        self.moves = []
        self.robber_due = False

    def propose(self, view):
        return None if self.pending else super().propose(view)

    def act(self, view):
        stock = super().act(view)
        if self.pending:
            root = self.roots[self.mode]
            assert (
                view.context.turn_number == root["turn"]
                and view.player_id == view.context.turn_owner
            )
            if self.robber_due and stock.kind == "MOVE_ROBBER":
                self.robber_due = False
                move = stock
            else:
                move = next(a for a in view.legal_actions if a == self.pending[0])
                self.pending = self.pending[1:]
            self.moves.append(asdict(move))
            return move
        old_needed = self.mode in ("shadow", "previous") and "previous" not in self.roots
        new_needed = self.mode in ("shadow", "extended") and "extended" not in self.roots
        if not (old_needed or new_needed):
            return stock
        proofs = inspect(self, view, stock, old_needed, new_needed)
        for arm, needed in zip(ARMS, (old_needed, new_needed), strict=True):
            if not needed or arm not in proofs:
                continue
            p = proofs[arm]
            self.roots[arm] = {
                "version": view.context.version,
                "turn": view.context.turn_number,
                "points": view.own_victory_points,
                "hand": view.hand,
                "stock": asdict(stock),
                **{k: v for k, v in asdict(p).items() if k != "path"},
                "path": [asdict(a) for a in p.path],
            }
            if self.mode == arm:
                self.pending = p.path[1:]
                self.robber_due = p.path[0].kind == KNIGHT
                self.moves.append(asdict(p.path[0]))
                return p.path[0]
        return stock


def play(slot, policy):
    run = ARENA["run_game"]
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = None
    actors = iter((policy, PlannerPolicy(), PlannerPolicy(), PlannerPolicy()))
    with (
        patch.dict("sys.modules", {"candidate": shim}),
        patch.dict(run.__globals__, {"PlannerPolicy": lambda: next(actors)}),
    ):
        return run(slot, "stock")


def compact(raw):
    return {k: raw[k] for k in ("winner", "turn", "points", "trace")}


def compare(args):
    slot, reference = args
    scout = Probe("shadow")
    baseline, stock_events = play(slot, scout)
    if reference is not None:
        assert ARENA["encode"](reference) == ARENA["encode"](baseline)
    outcome = {}
    for name in ARMS:
        root = scout.roots.get(name)
        if root is None:
            outcome[name] = {"root": None, **compact(baseline)}
            continue
        if name == "extended" and root == scout.roots.get("previous"):
            outcome[name] = outcome["previous"]
            continue
        policy = Probe(name)
        final, events = play(slot, policy)
        assert root == policy.roots[name]
        assert (
            not policy.pending and final["winner"] == slot["seat"] and final["turn"] == root["turn"]
        )
        assert not policy.robber_due
        assert baseline["deck"] == final["deck"] and all(
            x == y for x, y in zip(baseline["rolls"], final["rolls"])
        )
        begin = root["version"]
        assert [e for e in events if e[0] < begin] == [e for e in stock_events if e[0] < begin]
        acts = [e for e in events if e[0] >= begin]
        assert all(e[1:4] == [root["turn"], slot["seat"], "act"] for e in acts)
        assert [e[-1] for e in acts] == policy.moves
        assert [a for a in policy.moves if a["kind"] != "MOVE_ROBBER"] == root["path"]
        outcome[name] = {"root": root, "native_actions": policy.moves, **compact(final)}
    return {**slot, "stock": compact(baseline), "counts": dict(scout.counts), **outcome}


def source_pin():
    return {
        "game_sources": runpy.run_path(str(HERE.parent / "provenance.py"))["gameplay_digest"](),
        "provenance_helper": ARENA["sha"]((HERE.parent / "provenance.py").read_bytes()),
        "protocol": ARENA["sha"]((HERE / "PROTOCOL.md").read_bytes()),
        "policy": ARENA["sha"]((HERE / "cards.py").read_bytes()),
        "driver": ARENA["sha"]((HERE / "study.py").read_bytes()),
        "prior": ARENA["sha"]((OLD["HERE"] / "study.py").read_bytes()),
        "arena": ARENA["sha"]((ARENA["HERE"] / "arena.py").read_bytes()),
    }


def lock():
    path = HERE / "freeze.json"
    assert not path.exists()
    screens = {
        name: PANEL["schedule"](domain, 96)
        for name, domain in (("fresh", 811250), ("holdout", 811251))
    }
    new_hashes = {s["layout"] for slots in screens.values() for s in slots}
    assert len(new_hashes) == 192
    root = HERE.parents[3]
    audit = runpy.run_path(str(HERE.parents[1] / "v8-strategic-continuations/layouts.py"))
    sources = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", BASE, "docs/experiments"], cwd=root, text=True
    ).splitlines()
    previous = set()
    for p in sources:
        if p.endswith(("freeze.json", "/boards.json")):
            data = json.loads(subprocess.check_output(["git", "show", BASE + ":" + p], cwd=root))
            previous.update(audit["hashes"](data))
    assert not new_hashes & previous
    old = ARCHIVE()
    screens["archive"] = [{k: s[k] for k in SLOT} for s in old[192:288]]
    screens["motivating"] = [{k: old[111][k] for k in SLOT}]
    assert screens["motivating"][0]["board"] == 999342111
    ARENA["dump"](
        path,
        {
            "baseline": BASE,
            "sources": source_pin(),
            "prior_distinct": len(previous),
            "panels": screens,
        },
    )


def summarize(rows):
    out = {}
    for field in ("all", "peers", "mixed"):
        g = [r for r in rows if field in ("all", r["field"])]
        wins = {n: sum(r[n]["winner"] == r["seat"] for r in g) for n in ("stock", *ARMS)}
        arms = {}
        for n in ARMS:
            changed = [r for r in g if r[n]["root"]]
            arms[n] = {
                "proofs": len(changed),
                "sources": dict(Counter(r[n]["root"]["source"] for r in changed)),
                "changed_traces": sum(r[n]["trace"] != r["stock"]["trace"] for r in g),
                "gains_over_stock": sum(
                    r[n]["winner"] == r["seat"] != r["stock"]["winner"] for r in g
                ),
                "losses_to_stock": sum(
                    r["stock"]["winner"] == r["seat"] != r[n]["winner"] for r in g
                ),
                "earlier_same_winner": sum(
                    r[n]["winner"] == r["seat"] == r["stock"]["winner"]
                    and r[n]["turn"] < r["stock"]["turn"]
                    for r in g
                ),
            }
        counts = sum((Counter(r["counts"]) for r in g), Counter())
        out[field] = {
            "boards": len(g),
            "wins": wins,
            "arms": arms,
            "menus": dict(counts),
            "boards_with_menu": {k: sum(r["counts"].get(k, 0) > 0 for r in g) for k in counts},
            "gained_over_previous": sum(
                r["extended"]["winner"] == r["seat"] != r["previous"]["winner"] for r in g
            ),
            "lost_to_previous": sum(
                r["previous"]["winner"] == r["seat"] != r["extended"]["winner"] for r in g
            ),
        }
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("op", choices=["lock", "run", "check", "replay"])
    parser.add_argument("--stage", choices=["primary", "holdout"], default="primary")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if args.op == "lock":
        return lock()
    frozen = json.loads((HERE / "freeze.json").read_bytes())
    assert frozen["sources"] == source_pin()
    archived = {s["board"]: s["stock"] for s in ARCHIVE()}
    names = ("motivating", "fresh", "archive") if args.stage == "primary" else ("holdout",)
    if args.stage == "holdout":
        assert any(
            json.loads((HERE / (n + "-summary.json")).read_bytes())["groups"]["all"][
                "gained_over_previous"
            ]
            > 0
            for n in ("fresh", "archive")
        )
    if args.op == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            for name in names:
                slots = frozen["panels"][name]
                rows = []
                for i, row in enumerate(
                    pool.map(compare, [(s, archived.get(s["board"])) for s in slots]), 1
                ):
                    rows.append(row)
                    if i % 16 == 0:
                        print(name, i, len(slots), flush=True)
                raw = b"".join(ARENA["encode"](r) + b"\n" for r in rows)
                (HERE / (name + "-boards.jsonl.gz")).write_bytes(gzip.compress(raw, mtime=0))
                ARENA["dump"](
                    HERE / (name + "-summary.json"),
                    {"journal_sha256": ARENA["sha"](raw), "groups": summarize(rows)},
                )
    for n in names:
        raw = gzip.decompress((HERE / (n + "-boards.jsonl.gz")).read_bytes())
        rows = [json.loads(s) for s in raw.splitlines()]
        assert [{k: r[k] for k in SLOT} for r in rows] == frozen["panels"][n]
        outcome = {"journal_sha256": ARENA["sha"](raw), "groups": summarize(rows)}
        assert outcome == json.loads((HERE / (n + "-summary.json")).read_bytes())
        if args.op == "replay":
            for r in rows:
                if r["extended"]["root"] or r["previous"]["root"]:
                    slot = {k: r[k] for k in SLOT}
                    assert ARENA["encode"](compare((slot, archived.get(r["board"])))) == ARENA[
                        "encode"
                    ](r)
        print(n, outcome["groups"]["all"], flush=True)


if __name__ == "__main__":
    main()
