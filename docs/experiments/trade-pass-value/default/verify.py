"""Verify archived native-v6 cases and recover paired effects from joint win counts."""

import argparse
import gzip
import json
import sys

import numpy as np
from freeze import HERE, digest, runtime
from bridge import LearnedFallbackPolicy
from colonist_rl.adapters.observation_io import view_from_dict

sys.path.insert(0, str(HERE.parent / "model"))
from pass_model import explain
from run import BOARDS, terms


def archive(panel):
    with gzip.open(HERE / panel / "cases.jsonl.gz", "rt") as stream:
        yield from map(json.loads, stream)


def read(path):
    return json.loads(path.read_bytes())


def distinct_layouts():
    base = HERE.parent
    target = {r["layout"] for r in BOARDS.values()}
    other = [*read(base / "gameplay/boards.json")["boards"].values(),
             *read(base / "model/boards.json")["jobs"],
             *read(base / "holdout/boards.json")["boards"]]
    assert len(target) == len(BOARDS) == 209
    assert target.isdisjoint(r["layout"] for r in other)
    return len({r["layout"] for r in other})


def verify(name):
    panels = ("confirmation", "replication") if name == "combined" else (name,)
    by_key = {}
    rescored = 0
    for p in panels:
        for row in archive(p):
            key = (row["board"], row["seat"])
            assert key not in by_key
            by_key[key] = row
            board = BOARDS[str(key[0])]
            slot = next(s for s in board["slots"] if s["seat"] == key[1])
            assert p == board["panel"] and board["layout"] == row["layout"]
            assert row["chance"] == slot["chance"] and row["clockwise"] == slot["clockwise"]
            for arm, x in row["arms"].items():
                assert x["winner"] in range(4) and x["won"] == (x["winner"] == key[1])
                for w in x["windows"]:
                    if w["protected"]:
                        assert w["sent"] == w["protected"] and w["fallback"] is None
                    if w["fallback"] and arm == "learned":
                        assert w["sent"] == w["fallback"]
                    if w["fallback"] and arm == "pass":
                        assert w["sent"] in (w["fallback"], None)
                    if w["sent"]:
                        assert type(w["accepted"]) is bool
            for s in row["arms"]["pass"]["withheld_snapshots"]:
                view = view_from_dict(s["view"])
                assert view.player_id == row["seat"] and view.context.turn_number == s["turn"]
                learned = LearnedFallbackPolicy().propose(view)
                assert terms(learned) == s["offer"]
                assert explain(view, learned)["pass"]
                rescored += 1
    expected = {
        (int(b), s["seat"]) for b, x in BOARDS.items() if x["panel"] in panels for s in x["slots"]
    }
    assert expected == by_key.keys()
    boards = sorted({b for b, _ in by_key})
    stats = read(HERE / name / "summary.json")
    assert (stats["boards"], stats["assignments"], stats["arm_games"]) == (
        len(boards),
        len(expected),
        3 * len(expected),
    )
    rng = np.random.default_rng(199106897)
    draws = rng.integers(len(boards), size=(20000, len(boards))) if len(boards) > 1 else None
    totals = {}
    for metric, out in stats["contrasts"].items():
        left, right = metric.split("_minus_")
        vs = np.array(
            [
                [[int(by_key[b, i]["arms"][a]["won"]) for a in (left, right)] for i in range(4)]
                for b in boards
            ]
        )
        margins = (vs[:, :, 0] - vs[:, :, 1]).mean(axis=1)
        gained = int(np.sum((vs[:, :, 0] == 1) & (vs[:, :, 1] == 0)))
        lost = int(np.sum((vs[:, :, 0] == 0) & (vs[:, :, 1] == 1)))
        assert out["first_wins"] == vs[:, :, 0].sum() and out["second_wins"] == vs[:, :, 1].sum()
        assert out["discordant"] == [gained, lost] and np.isclose(margins.mean(), out["delta"])
        if draws is None:
            assert out["whole_board_ci95"] is None
        else:
            ci = np.quantile(margins[draws].mean(axis=1), [0.025, 0.975])
            assert np.allclose(ci, out["whole_board_ci95"])
        totals[metric] = [int(vs[:, :, 0].sum()), int(vs[:, :, 1].sum()), gained, lost]
    result = dict(
        target=runtime()["commit"],
        distinct_other_study_layouts_checked=distinct_layouts(),
        boards=len(boards),
        cases=len(by_key),
        joint_win_counts=totals,
        pass_decisions_recomputed=rescored,
        cases_sha256={p: digest(HERE / p / "cases.jsonl.gz") for p in panels},
        summary_sha256=digest(HERE / name / "summary.json"),
    )
    (HERE / name / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(name, len(boards), "native v6 boards verified", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "panel", nargs="+", choices=["smoke", "pilot", "confirmation", "replication", "combined"]
    )
    for p in parser.parse_args().panel:
        verify(p)
