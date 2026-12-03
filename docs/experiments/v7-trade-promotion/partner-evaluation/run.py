"""Run the conditional recipient-policy study on its independently assigned native v7 boards."""

from __future__ import annotations

import argparse
import gzip
import importlib.util
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import cache
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
GAMES = STUDY / "games"
sys.path.insert(0, str(STUDY))
sys.path.insert(0, str(GAMES))
native_spec = importlib.util.spec_from_file_location("partner_native_game", GAMES / "run.py")
game = importlib.util.module_from_spec(native_spec)
native_spec.loader.exec_module(game)
from partner.policy import PartnerPlanner

from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.learned_trade import LearnedTradePlanner, _recipient_can_trade
from colonist_rl.trades import validate_trade_offer

DATA = json.loads((HERE / "boards.json").read_bytes())["boards"]
CACHE = game.ROOT / "runs/v7-trade-promotion/partner-evaluation"
KNOWN = ("default", "learned", "candidate", "partner")
STAGES = ("smoke", "pilot", "confirmation", "adoption")


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return game.sha(path.read_bytes())


@cache
def screen():
    partner = STUDY / "partner"
    result = read(partner / "validation-results.json")
    coeff = read(partner / "coefficients.json")
    assert result["advance"], "Partner development did not meet its advancement criteria"
    assert result["contrasts"]["partner_minus_learned"]["difference"] >= 0.05
    assert result["metrics"]["brier_model"] < result["metrics"]["brier_training_rate"]
    assert result["coefficient_sha256"] == digest(partner / "coefficients.json")
    assert result["source_sha256"] == digest(partner / "validation.jsonl.gz")
    assert coeff["data_sha256"] == digest(partner / "fit.jsonl.gz")
    for path, expected in read(partner / "source-lock.json").items():
        assert digest(STUDY / path) == expected
    verification = read(partner / "verification.json")
    assert verification["coefficient_sha256"] == result["coefficient_sha256"]
    assert verification["source_lock_sha256"] == digest(partner / "source-lock.json")
    return result


def reference():
    decision = read(STUDY / "primary-verdict.json")
    for name, expected in decision["inputs"].items():
        assert digest(STUDY / name) == expected
    policy = decision["provisional_policy"]
    assert policy in ("learned", "candidate", "default", None)
    return "candidate" if policy == "candidate" else "learned"


@cache
def identity(arm):
    screen()
    paths = [
        "partner-evaluation/run.py",
        "partner-evaluation/boards.json",
        "partner-evaluation/PROTOCOL.md",
        "partner/policy.py",
        "partner/coefficients.json",
        "partner/validation-results.json",
        "partner/verification.json",
        "partner/source-lock.json",
    ]
    return {
        "native_source_lock": game.checked_lock("candidate" if arm == "candidate" else "learned"),
        "source": {n: digest(STUDY / n) for n in paths},
    }


def lock(arm):
    return game.sha(game.encode(identity(arm)))


@cache
def release(panel, arm):
    if arm in ("learned", "candidate"):
        assert arm == reference(), "Reference has not qualified"
    if panel in ("pilot", "confirmation"):
        previous = "smoke" if panel == "pilot" else "pilot"
        for board, slot in seats(previous):
            saved = game.read(filename(board, slot["seat"], arm))
            assert saved["stamp"] == stamp(board, slot, arm)
    if panel == "adoption":
        assert arm in ("default", "partner")
        prior = read(HERE / "confirmation" / "summary.json")
        assert prior["eligible"] and prior["reference"] == reference()
        assert prior["cases_sha256"] == digest(HERE / "confirmation" / "cases.jsonl.gz")


def focal_policy(name):
    return PartnerPlanner() if name == "partner" else game.native(name)


def simulate(board, slot, arm, *, observer=None):
    """Use native simulator unchanged and substitute only the book and policy factories."""
    focal = focal_policy(arm)
    assert focal.identity == "public-planner-v7" and type(focal).act is PlannerPolicy.act

    def audit(view, policy, window):
        if arm == "partner":
            original = LearnedTradePlanner.propose(policy, view)
            before = game.terms(original)
            after = window["sent"]
            window["learned_original"] = before
            if before is None or not window["fallback"]:
                assert before == after
            else:
                assert after is not None and before[1:] == after[1:]
                # Price and all costs are identical in the rerouted named offer.
                proposal = replace(original, recipient=after[0])
                assert validate_trade_offer(proposal, view, view.context)
                assert _recipient_can_trade(view, proposal)
        if observer is not None:
            observer(view, policy, window)

    def factory(name):
        assert name == arm
        return focal

    adoption = DATA[str(board)]["panel"] == "adoption"
    # The native driver builds each full-planner rival using the PlannerPolicy()
    # factory. At an all-adopter table each such factory returns a fresh D.
    native_slot = {**slot, "clockwise": ["v7"] * 3} if adoption else slot
    rival = PartnerPlanner if adoption else PlannerPolicy
    with (
        patch.object(game, "BOARDS", DATA),
        patch.object(game, "native", factory),
        patch.object(game, "PlannerPolicy", rival),
    ):
        return game.simulate(board, native_slot, arm, observe_window=audit)


def filename(board, seat, arm):
    return CACHE / arm / f"{board}-{seat}.json.gz"


def stamp(board, slot, arm):
    return {
        "board": board,
        "slot": slot,
        "layout": DATA[str(board)]["layout"],
        "arm": arm,
        "lock": lock(arm),
    }


def play_job(item):
    board, slot, arm = item
    panel = DATA[str(board)]["panel"]
    release(panel, arm)
    key = stamp(board, slot, arm)
    path = filename(board, slot["seat"], arm)
    if path.is_file():
        assert game.read(path)["stamp"] == key
        return
    result = simulate(board, slot, arm)
    game.write_file(
        path, gzip.compress(game.encode({"stamp": key, "run": result}) + b"\n", mtime=0)
    )


def seats(panel):
    for id_, spec in DATA.items():
        if spec["panel"] == panel:
            for slot in spec["slots"]:
                yield int(id_), slot


def expected_arms(panel):
    return ["default", "partner"] if panel == "adoption" else ["default", reference(), "partner"]


def publish(panel):
    arms = expected_arms(panel)
    records = bytearray()
    for board, slot in seats(panel):
        row = {
            "board": board,
            "seat": slot["seat"],
            "layout": DATA[str(board)]["layout"],
            "chance": slot["chance"],
            "clockwise": slot["clockwise"],
            "arms": {},
            "locks": {},
        }
        for arm in arms:
            release(panel, arm)
            saved = game.read(filename(board, slot["seat"], arm))
            assert saved["stamp"] == stamp(board, slot, arm)
            row["arms"][arm] = saved["run"]
            row["locks"][arm] = saved["stamp"]["lock"]
        records.extend(game.encode(row) + b"\n")
    out = HERE / panel / "cases.jsonl.gz"
    packed = gzip.compress(records, mtime=0)
    assert not out.exists() or out.read_bytes() == packed
    game.write_file(out, packed)
    print(panel, digest(out), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("operation", choices=["lock", "run", "publish"])
    ap.add_argument("panel", choices=STAGES)
    ap.add_argument("--arms", nargs="+", choices=KNOWN, default=["default", "partner"])
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    screen()
    if args.operation == "publish":
        publish(args.panel)
    else:
        for a in args.arms:
            release(args.panel, a)
            print(a, lock(a), flush=True)
        if args.operation == "run":
            jobs = [(b, s, a) for b, s in seats(args.panel) for a in args.arms]
            with ProcessPoolExecutor(max_workers=args.workers) as pool:
                for n, _ in enumerate(pool.map(play_job, jobs, chunksize=1), 1):
                    if n % 64 == 0 or n == len(jobs):
                        print(n, "/", len(jobs), "terminal games", flush=True)
