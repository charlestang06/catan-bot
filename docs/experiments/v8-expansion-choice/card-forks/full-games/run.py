"""Run or independently rescore the frozen one-shot card-first experiment."""

import argparse
import gzip
import importlib.util
import json
import platform
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import numpy as np

from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.race_action_effects import _key
from colonist_rl.simulator import corrected_game
from tools.fast_paired_study import _configure_worker, _single_thread_environment, _source_digest
from tools.joint_strategy_match import ChanceTape

HERE = Path(__file__).resolve().parent
ARENA_PATH = HERE.parents[1] / "arena.py"
FORKS_PATH = HERE.parent / "study.py"
spec = importlib.util.spec_from_file_location("expansion_arena", ARENA_PATH)
arena = importlib.util.module_from_spec(spec)
spec.loader.exec_module(arena)
DOMAIN = 998231
SEATS = range(4)


def identity():
    paths = [HERE / n for n in ("candidate.py", "run.py", "PROTOCOL.md")]
    paths += [ARENA_PATH, FORKS_PATH, arena.PANEL]
    return {
        "files": {str(p.relative_to(arena.STUDIES)): arena.sha(p.read_bytes()) for p in paths},
        "engine": verify_engine_installation(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "game_sources_and_lock": _source_digest(),
    }


def freeze():
    path = HERE / "freeze.json"
    if path.exists():
        raise ValueError("Schedule already frozen")
    prior = arena.previous_layouts()
    prior_panel = json.loads((arena.HERE / "freeze.json").read_bytes())["stages"]
    prior.update(s["layout"] for stage in prior_panel.values() for s in stage)
    env = corrected_game()
    prior.update(arena.layout(env.reset(997431000 + index).board) for index in range(48))
    slots = []
    for i in range(128):
        board, seat = DOMAIN * 1000 + i, (i // 2) % 4
        slots.append(
            {
                "board": board,
                "seat": seat,
                "field": arena.FIELDS[i % 2],
                "chance": _key(board, DOMAIN, seat),
                "layout": arena.layout(env.reset(board).board),
            }
        )
    layouts = {s["layout"] for s in slots}
    assert len(layouts) == len(slots) == 128 and not layouts & prior
    arena.dump(path, {"sources": identity(), "previous_layouts": len(prior), "schedule": slots})
    print("Frozen", arena.sha(path.read_bytes()), flush=True)


class AuditTape(ChanceTape):
    """Observe completed simulator purchases without changing any inputs to the policies."""

    def __init__(self, seed, driver, *, audits, **kwargs):
        super().__init__(seed, driver, **kwargs)
        self.audit = {"draws": {}, "settlements": [], "edges": driver.view.board.edges}
        audits.append(self.audit)

    def step(self, driver, view, action):
        draw = action.kind == "BUY_DEVELOPMENT_CARD" and view.player_id == driver.learner
        if draw:
            # The policy has selected its action. Check which single card actually leaves the deck.
            deck_before = tuple(driver.env.game.state.development_listdeck)
        result = super().step(driver, view, action)
        if draw:
            assert deck_before[:-1] == tuple(driver.env.game.state.development_listdeck)
            self.audit["draws"][view.context.version] = deck_before[-1]
        if action.kind == "BUILD_SETTLEMENT":
            self.audit["settlements"].append(
                (view.context.version, view.context.turn_number, view.player_id, action.target)
            )
        return result


def paired(slot):
    import candidate

    assert Path(candidate.__file__).resolve() == HERE / "candidate.py"
    audits = []
    with patch.object(arena, "ChanceTape", lambda *a, **kw: AuditTape(*a, audits=audits, **kw)):
        row = arena.paired(slot)
    assert len(audits) == 2
    decisions = row["challenger"]["decisions"]
    assert len(decisions) <= 1
    if decisions:
        d = decisions[0]
        change = d["version"]
        site = d["stock"]["target"]
        assert any(
            (v, p, t) == (change, slot["seat"], site) for v, _, p, t in audits[0]["settlements"]
        )
        audit = audits[1]
        neighbors = {n for e in audit["edges"] if site in e for n in e if n != site}
        assert neighbors and all(
            t != site and t not in neighbors for v, _, _, t in audit["settlements"] if v < change
        )
        outcome = {"status": "open_at_end"}
        for version, turn, seat, target in audit["settlements"]:
            if version <= change or (target != site and target not in neighbors):
                continue
            position = "exact" if site == target else "blocked_adjacent"
            owner = "focal" if seat == slot["seat"] else "rival"
            outcome = {
                "status": position + "_" + owner,
                "turn": turn,
                "seat": seat,
                "vertex": target,
            }
            break
        row["after_purchase"] = {"card": audit["draws"][change], "site": outcome}
    else:
        row["after_purchase"] = None
    return row


def verify(rows, slots):
    assert len(rows) == len(slots) == 128
    assert Counter((r["field"], r["seat"]) for r in rows) == {
        (f, s): 16 for f in arena.FIELDS for s in SEATS
    }
    for row, slot in zip(rows, slots, strict=True):
        assert all(row[key] == assigned for key, assigned in slot.items())
        stock, card = row["stock"], row["challenger"]
        for arm in (stock, card):
            assert (
                arm["winner"] in SEATS
                and len(arm["points"]) == 4
                and arm["points"][arm["winner"]] >= 10
            )
        assert stock["deck"] == card["deck"] and all(
            a == b for a, b in zip(stock["rolls"], card["rolls"])
        )
        decisions = card["decisions"]
        assert card["stats"].get("fired", 0) == len(decisions) <= 1
        assert bool(decisions) == bool(row["first_divergence"]) == (stock["trace"] != card["trace"])
        if not decisions:
            assert row["after_purchase"] is None and all(card[k] == v for k, v in stock.items())
            continue
        d = decisions[0]
        old, new = row["first_divergence"]
        assert old[:4] == new[:4] == [d["version"], d["turn"], slot["seat"], "act"]
        assert old[4]["kind"] == d["stock"]["kind"] == "BUILD_SETTLEMENT"
        assert old[4]["target"] == d["stock"]["target"] and old[4]["target"] is not None
        assert new[4]["kind"] == d["selected"]["kind"] == "BUY_DEVELOPMENT_CARD"
        assert new[4]["target"] is d["selected"]["target"] is None
        fate = row["after_purchase"]["site"]
        built = [
            t
            for t, kind, v in card["purchases"]
            if kind == "BUILD_SETTLEMENT" and v == d["stock"]["target"]
        ]
        assert built == ([fate["turn"]] if fate["status"] == "exact_focal" else [])


def outcomes(rows):
    groups = defaultdict(list)
    gained, lost = [], []
    wins = Counter(stock=0, challenger=0)
    statuses, draws = Counter(), Counter()
    fired = previous = funded = same_turn = 0
    for r in rows:
        successes = tuple(int(r[arm]["winner"] == r["seat"]) for arm in arena.ARMS)
        for arm, won in zip(arena.ARMS, successes, strict=True):
            wins[arm] += won
        delta = successes[1] - successes[0]
        groups[(r["field"], r["seat"])].append(delta)
        if delta == 1:
            gained.append(r["board"])
        if delta == -1:
            lost.append(r["board"])
        if r["after_purchase"] is not None:
            fired += 1
            d = r["challenger"]["decisions"][0]
            prior = d["prior_target"]
            previous += prior == d["stock"]["target"]
            funded += d["funded"]
            site = r["after_purchase"]["site"]
            statuses[site["status"]] += 1
            draws[r["after_purchase"]["card"]] += 1
            same_turn += site["status"] == "exact_focal" and site["turn"] == d["turn"]
    rng = np.random.default_rng(998231903)
    estimates = np.zeros(20000, dtype=int)
    for group in sorted(groups):
        vals = groups[group]
        estimates += rng.choice(vals, size=(len(estimates), len(vals))).sum(axis=1)
    n = len(rows)
    return {
        "boards": n,
        "wins": dict(wins),
        "delta_pp": 100 * (len(gained) - len(lost)) / n,
        "paired_ci95_pp": np.quantile(100 * estimates / n, [0.025, 0.975]).tolist(),
        "gained": gained,
        "lost": lost,
        "interventions": fired,
        "previously_named": previous,
        "funded": funded,
        "site": dict(statuses),
        "delivered_same_turn": same_turn,
        "drawn_cards": dict(draws),
    }


def summarize(rows, freeze_bytes, journal_bytes):
    fields = {
        f: outcomes([r for r in rows if f == "all" or r["field"] == f])
        for f in ("all", *arena.FIELDS)
    }
    all_results = fields["all"]
    examples = {}
    chosen = {label: all_results[label][0] for label in ("gained", "lost") if all_results[label]}
    delivered = next(
        (
            r
            for r in rows
            if r["after_purchase"] and r["after_purchase"]["site"]["status"] == "exact_focal"
        ),
        None,
    )
    if delivered:
        chosen["delivered"] = delivered["board"]
    for label, board in chosen.items():
        r = next(r for r in rows if r["board"] == board)
        examples[label] = {k: r[k] for k in ("board", "field", "seat", "after_purchase")}
        examples[label]["decision"] = r["challenger"]["decisions"][0]
        for arm in arena.ARMS:
            examples[label][arm] = {k: r[arm][k] for k in ("winner", "points", "turn")}
    return {
        "freeze_sha256": arena.sha(freeze_bytes),
        "journal_sha256": arena.sha(journal_bytes),
        "fields": fields,
        "examples": examples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("freeze", "play", "score", "replay"))
    parser.add_argument("--workers", type=int, default=5, choices=range(1, 9))
    args = parser.parse_args()
    if args.phase == "freeze":
        freeze()
        return
    freeze_bytes = (HERE / "freeze.json").read_bytes()
    lock = json.loads(freeze_bytes)
    slots = lock["schedule"]
    assert identity() == lock["sources"]
    journal, summary = HERE / "games.jsonl.gz", HERE / "summary.json"
    if args.phase == "play":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = list(pool.map(paired, slots))
        raw = b"".join(arena.encode(r) + b"\n" for r in rows)
        verify(rows, slots)
        journal.write_bytes(gzip.compress(raw, mtime=0))
    else:
        raw = gzip.decompress(journal.read_bytes())
        rows = [json.loads(line) for line in raw.splitlines()]
        verify(rows, slots)
    result = summarize(rows, freeze_bytes, raw)
    if args.phase == "play":
        arena.dump(summary, result)
    else:
        assert result == json.loads(summary.read_bytes())
    if args.phase == "replay":
        _configure_worker()
        selected = {
            slots[0]["board"],
            slots[1]["board"],
            *(e["board"] for e in result["examples"].values()),
        }
        for row, slot in zip(rows, slots, strict=True):
            if slot["board"] in selected:
                assert arena.encode(paired(slot)) == arena.encode(row)
        print("Reproduced complete pairs", sorted(selected))
    print(json.dumps(result["fields"]["all"]), flush=True)


if __name__ == "__main__":
    main()
