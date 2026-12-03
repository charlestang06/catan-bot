"""Compare the released learned v7 to v8 and replay both original pricing arms."""

import argparse
import gzip
import hashlib
import inspect
import json
import os
import platform
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).resolve().parent
PANEL = HERE.parent
ROOT = PANEL.parents[2]
MODULE = ROOT / "docs/experiments/v7-improvements/pricing/panel.py"
V7 = "573b42d98b75102823757a00f51c996b799903a0"
V8 = "131bbf4b41c8772835444bd641c121237bd24290"
LOCK = "0419522b8c19f33ea23ae31e3c13971e252c6cc5515d8b0321f49757b0b2d8ea"
JOURNAL = "cb4059dd1268da273ceead7db6d725cf844a204b32d92a8979d5dad1783a3154"
LEARNED = "protected-pricing+conditional-logit-road-dev-v1"
PROTECTED = "protected-pricing-v1"
DOMAIN = 986754
H = None
PHASE = None
POLICY = None


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def write(name, value):
    (HERE / name).write_text(json.dumps(value, indent=2) + "\n")


def pinned_inputs():
    book = (PANEL / "freeze.json").read_bytes()
    archive = gzip.decompress((PANEL / "games.jsonl.gz").read_bytes())
    assert digest(book) == LOCK and digest(archive) == JOURNAL
    lock = json.loads(book)
    assert digest(MODULE.read_bytes()) == lock["source"][str(MODULE.relative_to(ROOT))]
    return lock, list(map(json.loads, archive.splitlines()))


def sources(checkout, phase):
    base = checkout / "src/colonist_rl"
    result = {
        str(p.relative_to(checkout)): digest(p.read_bytes()) for p in sorted(base.rglob("*.py"))
    }
    lock, _ = pinned_inputs()
    for key, saved in lock["source"].items():
        if key.startswith("tools/"):
            assert digest((checkout / key).read_bytes()) == saved, key
    release = V7 if phase == "v7" else V8
    subprocess.run(
        ["git", "diff", "--quiet", release, "--", "src/colonist_rl"], cwd=checkout, check=True
    )
    tracked = (
        subprocess.check_output(
            ["git", "ls-tree", "-r", "--name-only", release, "src/colonist_rl"], cwd=checkout
        )
        .decode()
        .splitlines()
    )
    assert set(result) == {name for name in tracked if name.endswith(".py")}
    return result


class Audit:
    def __init__(self, learned):
        if PHASE == "v7":
            assert learned
            self.policy = POLICY()  # the released constructor, including its default price
        else:
            self.policy = POLICY(learned_trades=learned)
        self.learned = learned
        self.windows = []
        self.protected = Counter()
        assert self.policy.identity == "public-planner-" + PHASE
        assert self.policy.trade_identity == (LEARNED if learned else PROTECTED)
        assert self.policy._bank_settlement is None

    def propose(self, view):
        from colonist_rl.planner.priced_trade import protected_priced_trade_decision

        self.windows.append(view.context.turn_number)
        offer = self.policy.propose(view)
        if self.learned:
            oracle = H.ORIGINAL_PROPOSE(self.policy, view)
            if oracle != offer:
                assert PHASE == "v8" and offer is None and oracle is not None
                assert H.find_road_building_finish(view)
                self.protected["v8_road_finish_veto"] += 1
            if offer is not None and offer.offer_id.startswith("choice-"):
                assert (
                    protected_priced_trade_decision(view, finisher=self.policy._finisher).offer
                    is None
                )
                self.protected["fallback_sent"] += 1
        return offer


def select_peer(*, road_building_finish):
    assert road_building_finish is False
    options = {} if PHASE == "v7" else {"road_building_finish": False}
    actor = POLICY(learned_trades=False, **options)
    assert actor.identity == "public-planner-v7" and actor.trade_identity == PROTECTED
    return actor


def init(phase, checkout):
    global H, PHASE, POLICY
    PHASE = phase
    sys.path[:0] = [str(checkout / "src"), str(checkout)]
    from colonist_rl.engine_identity import verify_engine_installation
    from colonist_rl.planner import PlannerPolicy
    from tools.fast_paired_study import _configure_worker

    assert Path(inspect.getfile(PlannerPolicy)).resolve().is_relative_to(checkout / "src")
    _configure_worker()
    POLICY = PlannerPolicy
    assert POLICY().trade_identity == LEARNED
    assert POLICY().identity == "public-planner-" + phase
    assert verify_engine_installation() == pinned_inputs()[0]["engine"]
    source = MODULE.read_text()
    if phase == "v7":
        # The original v7 package predates this v8-only audit import. The v7 audit above
        # asserts full agreement with the original learned proposer, so it never uses it.
        line = "from colonist_rl.planner.road_building_finish import find_road_building_finish\n"
        assert source.count(line) == 1
        source = source.replace(line, "")
    H = ModuleType("frozen_v8_panel")
    H.__file__ = str(MODULE)
    exec(compile(source, str(MODULE), "exec"), H.__dict__)  # noqa: S102
    H.DOMAIN = DOMAIN
    H.PriceAudit = Audit
    H.PlannerPolicy = select_peer
    if phase == "v7":
        new_match = H.new_match

        def old_driver(*args):
            driver = new_match(*args)
            # This attribute labels the new optional second-window modes. The v7
            # driver's built-in single-window rule is also checked by its live windows.
            assert not hasattr(driver, "planner_trade_timing")
            driver.planner_trade_timing = "single"
            return driver

        H.new_match = old_driver


def run_board(index):
    shared = {
        "board": DOMAIN * 1000 + index,
        "field": ("peer", "mixed")[index % 2],
        "seat": index // 2 % 4,
    }
    if PHASE == "v7":
        return {**shared, "learned": H.play(index, True)}
    return H.pair(index)


def compare(rows, expected):
    import numpy as np

    fields = {}
    for field in ("all", "peer", "mixed"):
        cases = [
            (a, b) for a, b in zip(rows, expected, strict=True) if field in ("all", a["field"])
        ]
        gained = lost = wins7 = wins8 = changed = 0
        strata = {}
        for r, ref in cases:
            assert all(r[k] == ref[k] for k in ("board", "seat", "field"))
            left, right = r["learned"], ref["learned"]
            assert left["deck"] == right["deck"] and all(
                a == b for a, b in zip(left["rolls"], right["rolls"])
            )
            a, b = (g["winner"] == r["seat"] for g in (left, right))
            wins7 += a
            wins8 += b
            gained += b and not a
            lost += a and not b
            changed += left["trace"] != right["trace"]
            strata.setdefault((r["field"], r["seat"]), []).append(int(b) - int(a))
        rng = np.random.default_rng(986754733)
        draws = np.zeros(20000)
        for k in sorted(strata):
            vals = np.array(strata[k])
            draws += rng.choice(vals, (20000, len(vals))).sum(axis=1)
        fields[field] = {
            "boards": len(cases),
            "v7_wins": wins7,
            "v8_wins": wins8,
            "gained": gained,
            "lost": lost,
            "delta_pp": 100 * (gained - lost) / len(cases),
            "ci95_pp": (100 * np.quantile(draws / len(cases), [0.025, 0.975])).tolist(),
            "changed_traces": changed,
            "identical_complete_records": sum(a["learned"] == b["learned"] for a, b in cases),
        }
    return fields


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("v7", "v8", "score"))
    p.add_argument("--checkout", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, choices=range(1, 9), default=5)
    p.add_argument("--cache", type=Path, default=ROOT / "runs/v8-pricing-release")
    args = p.parse_args()
    phase = args.phase
    lock, expected = pinned_inputs()
    if phase == "score":
        raw = gzip.decompress((HERE / "v7-learned.jsonl.gz").read_bytes())
        rows = [json.loads(r) for r in raw.splitlines()]
        assert len(rows) == len(expected) == 256
        v7 = json.loads((HERE / "v7-verification.json").read_text())
        v8 = json.loads((HERE / "v8-verification.json").read_text())
        assert v7["source_commit"] == V7 and v8["source_commit"] == V8
        assert v7["freeze_sha256"] == v8["freeze_sha256"] == LOCK
        assert digest(raw) == v7["journal_sha256"] and v8["journal_sha256"] == JOURNAL
        result = {
            "learned_comparison": compare(rows, expected),
            "verified_v8_games": 512,
            "v7_learned_journal": v7["journal_sha256"],
            "v8_journal": JOURNAL,
        }
        write("summary.json", result)
        print(json.dumps(result, indent=2))
        return
    checkout = args.checkout.resolve()
    manifest = sources(checkout, phase)
    identity = digest(encode([phase, manifest, digest(Path(__file__).read_bytes()), LOCK, JOURNAL]))
    cache = args.cache / identity
    cache.mkdir(parents=True, exist_ok=True)
    for k in (
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OMP_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ[k] = "1"
    todo = [i for i in range(256) if not (cache / f"{i}.json").is_file()]
    with ProcessPoolExecutor(args.workers, initializer=init, initargs=(phase, checkout)) as pool:
        for n, (i, r) in enumerate(zip(todo, pool.map(run_board, todo), strict=True), 1):
            if phase == "v8":
                assert encode(r) == encode(expected[i]), f"release diverged on {r['board']}"
            target = cache / f"{i}.json"
            temp = target.with_suffix(".tmp")
            temp.write_bytes(encode(r))
            os.replace(temp, target)
            if n % 32 == 0:
                print(f"{phase}: {256 - len(todo) + n}/256 boards", flush=True)
    rows = [json.loads((cache / f"{i}.json").read_bytes()) for i in range(256)]
    assert all(
        all(r[key] == fixture[key] for key in ("board", "seat", "field"))
        for r, fixture in zip(rows, lock["schedule"], strict=True)
    )
    raw = b"".join(encode(r) + b"\n" for r in rows)
    if phase == "v8":
        assert digest(raw) == JOURNAL
    else:
        (HERE / "v7-learned.jsonl.gz").write_bytes(gzip.compress(raw, mtime=0))
    write(
        phase + "-verification.json",
        {
            "version": phase,
            "games": 256 if phase == "v7" else 512,
            "source_commit": V7 if phase == "v7" else V8,
            "source": manifest,
            "engine": lock["engine"],
            "python": platform.python_version(),
            "harness_sha256": digest(MODULE.read_bytes()),
            "journal_sha256": digest(raw),
            "freeze_sha256": LOCK,
        },
    )


if __name__ == "__main__":
    main()
