"""Cross both purchases with three follow-on plans at the fresh public incumbent tie."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from functools import cache
from unittest.mock import patch

import forks
import roots

HERE = roots.HERE
POSITIONS = HERE.parent / "positions"
BOARD = 998733036
ARMS = {"card": "BUY_DEVELOPMENT_CARD", "settlement": "BUILD_SETTLEMENT"}


@cache
def root():
    old = forks.load("crossed_old_screen", roots.STUDIES / "largest-army-race/positions/screen.py")
    slot = next(
        s
        for s in json.loads((POSITIONS / "freeze.json").read_bytes())["schedule"]
        if s["board"] == BOARD
    )
    original = next(r for r in roots.data(POSITIONS / "screen.jsonl.gz") if r["board"] == BOARD)
    with patch.object(old.panel, "DOMAIN", 998733):
        row, checkpoint = old.panel.capture(slot)
    assert roots.encode(row) == roots.encode(original)
    return row, checkpoint


def run(i):
    r, checkpoint = root()
    seed = forks.K(998733, BOARD, r["seat"], i, 1)
    lines = {}
    for arm, kind in ARMS.items():
        d, a = deepcopy(checkpoint["state"])
        tape = roots.ARENA["ChanceTape"](seed, d, reuse_observations=True)
        deck = roots.sha(roots.encode(d.env.game.state.development_listdeck))
        face = d.env.game.state.development_listdeck[-1]
        v = d.view
        move = next(x for x in v.legal_actions if x == checkpoint[kind])
        step = tape.step(d, v, move)
        assert not step.terminated and not step.truncated
        v = roots.BASE["offer"](d, a)
        assert roots.ordinary(v) and v.player_id == r["seat"]
        targets = roots.destinations(v, r["target"] if arm == "card" else None)
        if arm == "card":
            assert targets and targets["site"] == r["target"]
        if arm == "settlement":
            assert any(
                b.vertex == r["target"] and b.owner == r["seat"] and b.level == 1
                for b in v.buildings
            )
            # After taking the last nearby site, an expansion commitment has
            # no actionable target even though the new city target is valid.
            targets = targets or {"site": None, "edge": None}
            targets["city"] = r["target"]
        position = {"turn": v.context.turn_number, "targets": targets}
        branches = {}
        for plan in forks.plans.PLANS:
            dd, aa, tt = deepcopy((d, a, tape))
            available = plan == "stock" or targets[plan] is not None
            branches[plan] = forks.play(dd, aa, tt, position, plan if available else "stock")
        forks.matched(branches)
        lines[arm] = {
            "targets": targets,
            "deck_before_purchase": deck,
            "top_card_before_purchase": face,
            "plans": branches,
        }
    assert lines["card"]["deck_before_purchase"] == lines["settlement"]["deck_before_purchase"]
    assert (
        lines["card"]["top_card_before_purchase"] == lines["settlement"]["top_card_before_purchase"]
    )
    return {"index": i, "seed": seed, **lines}


def sources():
    paths = [
        HERE / "crossed.py",
        HERE / "CROSSED.md",
        HERE / "fork-lock.json",
        POSITIONS / "screen.jsonl.gz",
        POSITIONS / "freeze.json",
    ]
    return {str(p.relative_to(roots.STUDIES)): roots.sha(p.read_bytes()) for p in paths}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "run", "verify"))
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    lock = HERE / "crossed-lock.json"
    if args.phase == "lock":
        assert not lock.exists()
        roots.dump(lock, sources())
        return
    assert json.loads(lock.read_bytes()) == sources()
    dest = HERE / "crossed.jsonl.gz"
    if args.phase == "run":
        with (
            forks._single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=forks._configure_worker) as pool,
        ):
            roots.save(dest, list(pool.map(run, range(12))))
    games = roots.data(dest)
    assert [g["index"] for g in games] == list(range(12))
    result = {}
    for arm in ARMS:
        result[arm] = {}
        for plan in forks.plans.PLANS:
            lines = [g[arm]["plans"][plan] for g in games]
            result[arm][plan] = {
                "winner_counts": [sum(l["winner"] == s for l in lines) for s in range(4)],
                "focal_took_from_incumbent_by_four": sum(
                    any(
                        turn <= 64 and old == 3 and new == 2
                        for turn, old, new in l["army_transfers"]
                    )
                    for l in lines
                ),
            }
    out = HERE / "crossed-summary.json"
    if args.phase == "run":
        roots.dump(out, result)
    else:
        assert result == json.loads(out.read_bytes())
        raw = next(r for r in roots.data(POSITIONS / "pairs.jsonl.gz") if r["board"] == BOARD)
        for g, f in zip(games, raw["futures"], strict=True):
            assert g["seed"] == f["seed"]
            for arm in ARMS:
                a, b = g[arm]["plans"]["stock"], f[arm]
                assert all(a[k] == b[k] for k in ("winner", "points", "turn", "rolls"))
                assert g[arm]["deck_before_purchase"] == b["deck"]
    print(result)


if __name__ == "__main__":
    main()
