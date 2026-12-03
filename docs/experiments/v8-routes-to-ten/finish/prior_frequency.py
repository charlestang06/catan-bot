"""A separately locked independent frequency test of the original Plenty actor."""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from math import comb

from cards import HERE, OLD, already_winning
from study import ARENA, BASE, PANEL, SLOT, compact, play, source_pin

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment


class PriorShadow(PlannerPolicy):
    def __init__(self):
        super().__init__()
        self.first = None
        self.all_turns = set()
        self.searched_turns = set()
        self.all_menus = 0
        self.searched_menus = 0
        self.protected = 0

    def act(self, view):
        stock = super().act(view)
        if not OLD["eligible"](view):
            return stock
        self.all_menus += 1
        self.all_turns.add(view.context.turn_number)
        if self.first:
            return stock
        self.searched_menus += 1
        self.searched_turns.add(view.context.turn_number)
        if already_winning(view, stock, self._finisher):
            self.protected += 1
        elif planned := OLD["prove"](view, stock):
            self.first = (view.context.version, view.context.turn_number, tuple(planned))
        return stock


def pair(slot):
    shadow = PriorShadow()
    base, common_events = play(slot, shadow)
    alt = base
    root = None
    if shadow.first:
        policy = OLD["Plenty"]()
        alt, events = play(slot, policy)
        version, turn, route = shadow.first
        assert policy.root and policy.root["version"] == version and policy.root["turn"] == turn
        assert len(route) == len(policy.root["path"]) and not policy.pending
        assert (policy.menus, len(policy.turns), policy.guarded) == (
            shadow.searched_menus,
            len(shadow.searched_turns),
            shadow.protected,
        )
        assert (
            alt["winner"] == slot["seat"]
            and alt["turn"] == turn
            and alt["points"][slot["seat"]] >= 10
        )
        assert [e for e in events if e[0] < version] == [e for e in common_events if e[0] < version]
        steps = [e for e in events if e[0] >= version]
        assert all(e[1:4] == [turn, slot["seat"], "act"] for e in steps)
        assert [e[-1] for e in steps] == policy.root["path"]
        assert base["deck"] == alt["deck"] and all(
            x == y for x, y in zip(base["rolls"], alt["rolls"])
        )
        root = policy.root
    return {
        **slot,
        "stock": compact(base),
        "previous": compact(alt),
        "root": root,
        "all_stock_eligible_menus": shadow.all_menus,
        "all_stock_eligible_turns": len(shadow.all_turns),
        "searched_menus": shadow.searched_menus,
        "searched_turns": len(shadow.searched_turns),
        "protected_menus": shadow.protected,
    }


def bound(count, n, alpha, lower):
    if lower and count == 0:
        return 0.0
    if not lower and count == n:
        return 1.0
    # For a lower bound solve P(X>=k)=alpha; for upper solve P(X<=k)=alpha.
    cutoff = count - 1 if lower else count
    target = 1 - alpha if lower else alpha
    left, right = 0.0, 1.0
    for _ in range(60):
        p = (left + right) / 2
        cdf = sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(cutoff + 1))
        if cdf > target:
            left = p
        else:
            right = p
    return (left + right) / 2


def summary(rows):
    out = {}
    for field in ("all", "peers", "mixed"):
        g = [r for r in rows if field in ("all", r["field"])]
        n = len(g)
        stock = sum(r["stock"]["winner"] == r["seat"] for r in g)
        alt = sum(r["previous"]["winner"] == r["seat"] for r in g)
        gain = sum(r["previous"]["winner"] == r["seat"] != r["stock"]["winner"] for r in g)
        lost = sum(r["stock"]["winner"] == r["seat"] != r["previous"]["winner"] for r in g)
        counts = {
            "eligible_boards": sum(r["all_stock_eligible_menus"] > 0 for r in g),
            "proof_boards": sum(bool(r["root"]) for r in g),
            "winner_flips": gain + lost,
            "gains": gain,
            "losses": lost,
            "changed_traces": sum(r["stock"]["trace"] != r["previous"]["trace"] for r in g),
        }
        out[field] = {
            "boards": n,
            "stock_wins": stock,
            "previous_wins": alt,
            "earlier_wins": sum(
                r["stock"]["winner"] == r["previous"]["winner"] == r["seat"]
                and r["previous"]["turn"] < r["stock"]["turn"]
                for r in g
            ),
            **{
                k: sum(r[k] for r in g)
                for k in (
                    "all_stock_eligible_menus",
                    "all_stock_eligible_turns",
                    "searched_menus",
                    "searched_turns",
                    "protected_menus",
                )
            },
            **counts,
            "exact_binomial": {
                k: {
                    "ci95": [bound(v, n, 0.025, True), bound(v, n, 0.025, False)],
                    "upper_one_sided_95": bound(v, n, 0.05, False),
                }
                for k, v in counts.items()
            },
        }
    return out


def pin():
    return {
        "baseline": BASE,
        "paired_driver_and_original_agent": source_pin(),
        "code": ARENA["sha"]((HERE / "prior_frequency.py").read_bytes()),
        "protocol": ARENA["sha"]((HERE / "PRIOR-FREQUENCY.md").read_bytes()),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("op", choices=["lock", "run", "check", "replay"])
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    manifest = HERE / "prior-frequency-freeze.json"
    if args.op == "lock":
        assert not manifest.exists()
        slots = PANEL["schedule"](811252, 128)
        frozen = json.loads((HERE / "freeze.json").read_bytes())
        previous = {s["layout"] for groups in frozen["panels"].values() for s in groups}
        prior = OLD["HERE"] / "fresh-freeze.json"
        previous.update(s["layout"] for s in json.loads(prior.read_bytes())["schedule"])
        assert len({s["layout"] for s in slots}) == 128 and not (
            {s["layout"] for s in slots} & previous
        )
        ARENA["dump"](manifest, {"input": pin(), "schedule": slots})
        return
    frozen = json.loads(manifest.read_bytes())
    assert pin() == frozen["input"]
    slots = frozen["schedule"]
    path = HERE / "prior-frequency-boards.jsonl.gz"
    if args.op == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for i, row in enumerate(pool.map(pair, slots), 1):
                rows.append(row)
                if i % 16 == 0:
                    print("plenty frequency", i, len(slots), flush=True)
        raw = b"".join(ARENA["encode"](r) + b"\n" for r in rows)
        path.write_bytes(gzip.compress(raw, mtime=0))
    raw = gzip.decompress(path.read_bytes())
    rows = [json.loads(s) for s in raw.splitlines()]
    for r, s in zip(rows, slots, strict=True):
        assert {k: r[k] for k in SLOT} == s
        if r["root"] is None:
            assert r["stock"] == r["previous"]
        else:
            assert (
                r["seat"] == r["previous"]["winner"] and r["root"]["turn"] == r["previous"]["turn"]
            )
        if args.op == "replay" and (r["root"] or r["board"] == slots[0]["board"]):
            assert ARENA["encode"](pair(s)) == ARENA["encode"](r)
    result = {"journal_sha256": ARENA["sha"](raw), "groups": summary(rows)}
    output = HERE / "prior-frequency-summary.json"
    if args.op == "run":
        ARENA["dump"](output, result)
    else:
        assert result == json.loads(output.read_bytes())
    print(result["groups"]["all"])


if __name__ == "__main__":
    main()
