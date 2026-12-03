"""Replay frozen full-game results with the prospective deployed default constructor."""

import argparse
import gzip
import inspect
import json
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "games"))
import run as game
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.learned_trade import LearnedTradePlanner


def protected():
    # Earlier packaged versions expose learnt pricing as a boolean.
    if "trade_pricing" in inspect.signature(PlannerPolicy).parameters:
        return PlannerPolicy(trade_pricing="protected")
    return PlannerPolicy(learned_trades=False)


def read_rows(path):
    with gzip.open(path, "rt") as stream:
        return {(r["board"], r["seat"]): r for r in map(json.loads, stream)}


def compare(saved, result, label):
    assert result["trace"] == saved["trace"] and result["winner"] == saved["winner"], label
    assert (
        result["setup"] == saved["setup"]
        and json.loads(json.dumps(result["rolls"])) == saved["rolls"]
    ), label
    assert result["paid_builds"] == saved["paid_builds"], label
    for new, old in zip(result["windows"], saved["windows"], strict=True):
        assert all(
            new.get(k) == old.get(k)
            for k in (
                "turn",
                "sent",
                "offer_id",
                "accepted",
                "first_paid",
                "plan_target",
                "plan_route",
            )
        )
    return dict(
        trace=result["trace"],
        winner=result["winner"],
        proposal_windows=len(result["windows"]),
        accepted=sum(bool(w.get("accepted")) for w in result["windows"]),
    )


def terminal_checks(winner, panel):
    subgroup = HERE / "partner-evaluation" if winner == "partner" else HERE / "games"
    book = json.loads((subgroup / "boards.json").read_bytes())["boards"]
    rows = read_rows(subgroup / panel / "cases.jsonl.gz")
    keys = sorted(rows)
    fixed = keys if panel == "smoke" else [keys[0], keys[5], keys[-1]]
    checks = []
    for board, seat in fixed:
        spec = book[str(board)]
        slot = next(s for s in spec["slots"] if s["seat"] == seat)
        row = rows[board, seat]
        for arm, factory in ((winner, PlannerPolicy), ("default", protected)):
            # The main trial held opponents at the original protected v7. The
            # separate adoption archive uses the new price at all three rivals.
            with (
                patch.dict(game.BOARDS, {str(board): spec}),
                patch.object(game, "PlannerPolicy", protected),
                patch.object(game, "native", lambda _: factory()),
            ):
                result = game.simulate(board, slot, "default" if arm == "default" else "candidate")
            saved = row["arms"][arm]
            evidence = compare(saved, result, (board, seat, arm))
            checks.append(dict(board=board, seat=seat, policy=arm, **evidence))
    return checks


def check_adoption(winner):
    if winner == "partner":
        # These cases are stored by the shared native runner and contain its
        # full public offer records, including prices and destination plans.
        sub = HERE / "partner-evaluation"
        book = json.loads((sub / "boards.json").read_bytes())["boards"]
        rows = read_rows(sub / "adoption/cases.jsonl.gz")
    else:
        sub = HERE / "adoption"
        book = {
            str(r["board"]): r for r in json.loads((sub / "boards.json").read_bytes())["boards"]
        }
        rows = read_rows(sub / "cases.jsonl.gz")
    keys = sorted(rows)
    results = []
    for board, seat in (keys[0], keys[5], keys[-1]):
        spec = book[str(board)]
        slot = next(s for s in spec["slots"] if s["seat"] == seat) | dict(clockwise=["v7"] * 3)
        for arm, factory in ((winner, PlannerPolicy), ("default", protected)):
            with (
                patch.dict(game.BOARDS, {str(board): spec}),
                patch.object(game, "PlannerPolicy", PlannerPolicy),
                patch.object(game, "native", lambda _: factory()),
            ):
                current = game.simulate(board, slot, "default" if arm == "default" else "candidate")
            saved = rows[board, seat]["arms"][arm]
            assert current["trace"] == saved["trace"] and current["winner"] == saved["winner"]
            assert (
                current["setup"] == saved["setup"]
                and json.loads(json.dumps(current["rolls"])) == saved["rolls"]
            )
            results.append(
                dict(
                    board=board,
                    seat=seat,
                    policy=arm,
                    trace=current["trace"],
                    winner=current["winner"],
                )
            )
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("winner", choices=["learned", "candidate", "partner"])
    parser.add_argument("panel", choices=["smoke", "pilot", "confirmation", "adoption"])
    parser.add_argument(
        "--source",
        type=Path,
        required=True,
        help="Exact expected src directory or wheel extraction root",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assert Path(inspect.getfile(PlannerPolicy)).resolve().is_relative_to(args.source.resolve())
    assert PlannerPolicy().identity == "public-planner-v7"
    assert protected().trade_identity == "protected-pricing-v1"
    assert LearnedTradePlanner().trade_identity == "protected-pricing+conditional-logit-road-dev-v1"
    rec = (
        check_adoption(args.winner)
        if args.panel == "adoption"
        else terminal_checks(args.winner, args.panel)
    )
    out = dict(
        winner=args.winner,
        panel=args.panel,
        trade_identity=PlannerPolicy().trade_identity,
        checks=rec,
    )
    args.output.write_text(json.dumps(out, indent=2) + "\n")
    print(len(rec), "default-constructor and rollback-policy game replays reproduced")
