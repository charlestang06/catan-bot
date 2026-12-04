"""Compare stock and priced play from the Season 35 brick-port draft."""

import argparse
import gzip
import hashlib
import json
import runpy
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[2]
ROOT = STUDIES.parents[1]
PRIOR = STUDIES / "v8-conditional-settlement/brick-port"
historical = runpy.run_path(str(PRIOR / "study.py"))
play_game = historical["game"]
packed = historical["packed"]
TAPES = range(32, 80)
DIRECTIONS = tuple(historical["ROADS"])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, record):
    path.write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")


def identity():
    prior_lock = STUDIES / "waiting-cost-pricer/arena/freeze.json"
    metadata = json.loads(prior_lock.read_bytes())["sources"]
    for name, expected in metadata["runtime_imports"].items():
        assert digest((ROOT / name).read_bytes()) == expected, name
    paths = [
        HERE / "study.py",
        HERE.parent / "PROTOCOL.md",
        PRIOR / "study.py",
        STUDIES / "competitive-opening-2026-12-02/replay-fork/replay.py",
        STUDIES / "tournament-replays-2026-12-02/data/champs-s35-d1.jsonl.gz",
        STUDIES / "tournament-replays-2026-12-02/data/champs-s35-d1-openings.jsonl.gz",
        prior_lock,
    ]
    return {
        "files": {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in paths},
        "tapes": list(TAPES),
        "directions": list(DIRECTIONS),
        "domain": historical["DOMAIN"],
    }


class Recorder(PlannerPolicy):
    def __init__(self):
        super().__init__(waiting_cost=True)
        self.before = None

    def act(self, view):
        first = self.waiting_cost_decision is None
        move = super().act(view)
        if first and self.waiting_cost_decision is not None:
            self.before = observation_to_dict(view)
        return move

    @property
    def decisions(self):
        quote = self.waiting_cost_decision
        return [quote] if quote and quote["selected"]["kind"] == "BUY_DEVELOPMENT_CARD" else []


def play(index, direction, enabled):
    actor = Recorder() if enabled else None
    trace = []
    face = []

    class Trace(ChanceTape):
        def step(self, driver, view, action):
            event = (
                view.context.version,
                view.context.turn_number,
                view.player_id,
                asdict(view.context.offer) if view.context.offer else None,
                asdict(action),
            )
            trace.append(event)
            intervention = actor.waiting_cost_decision if actor else None
            is_draw = (
                intervention
                and intervention["version"] == view.context.version
                and action.kind == "BUY_DEVELOPMENT_CARD"
            )
            if is_draw:
                before = tuple(driver.env.game.state.development_listdeck)
            step = super().step(driver, view, action)
            if is_draw:
                assert before[:-1] == tuple(driver.env.game.state.development_listdeck)
                face.append(before[-1])
            return step

    with patch.dict(
        play_game.__globals__, {"ChanceTape": Trace, "CardFirstPlanner": lambda: actor}
    ):
        result = play_game(index, direction, enabled)
    decision = actor.waiting_cost_decision if actor else None
    assert len(face) == len(result.pop("intervention"))
    result["trace"] = digest(packed(trace))
    return result, trace, decision, face, actor.before if actor else None


def pair(index, direction):
    a, stock, _, _, _ = play(index, direction, False)
    b, priced, decision, face, before = play(index, direction, True)
    assert a["deck"] == b["deck"] and a["setup"] == b["setup"]
    assert all(x == y for x, y in zip(a["rolls"], b["rolls"]))
    if face:
        first = next((x, y) for x, y in zip(stock, priced) if x != y)
        x, y = first
        assert x[:4] == y[:4] and x[0] == decision["version"] and x[2] == 0
        assert all(x[-1][k] == v for k, v in decision["stock"].items())
        assert all(y[-1][k] == v for k, v in decision["selected"].items())
    else:
        assert a == b and stock == priced
    return {"stock": a, "priced": b, "decision": decision, "face": face, "before": before}


def collect(index):
    games = {road: pair(index, road) for road in DIRECTIONS}
    base = games["harbor"]["stock"]
    for game in games.values():
        for arm in ("stock", "priced"):
            other = game[arm]
            assert base["deck"] == other["deck"]
            assert all(x == y for x, y in zip(base["rolls"], other["rolls"]))
    return {"index": index, "games": games}


def summarize(rows):
    assert [r["index"] for r in rows] == list(TAPES)
    summary = {}
    for road in DIRECTIONS:
        games = [r["games"][road] for r in rows]
        cases = [r["index"] for r, g in zip(rows, games, strict=True) if g["face"]]
        gains, losses = [], []
        for r, g in zip(rows, games, strict=True):
            a, b = g["stock"], g["priced"]
            assert (a["trace"] != b["trace"]) == bool(g["face"])
            assert all(x["points"][x["winner"]] >= 10 for x in (a, b))
            if a["wins"] != b["wins"]:
                (gains if b["wins"] else losses).append(r["index"])
        summary[road] = {
            "eligible": sum(g["decision"] is not None for g in games),
            "card_indices": cases,
            "brick_port_deferrals": sum(
                bool(g["face"]) and g["decision"]["stock"]["target"] == 33 for g in games
            ),
            "wins_gained": gains,
            "wins_lost": losses,
        }
        for arm in ("stock", "priced"):
            summary[road][arm] = {
                "wins": sum(g[arm]["wins"] for g in games),
                "exact_port_acquisitions": sum(g[arm]["brick_settled"] for g in games),
                "futures_using_port": sum(bool(g[arm]["exchanges"]) for g in games),
                "brick_exchanges": sum(g[arm]["exchanges"] for g in games),
            }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("freeze", "run", "score", "replay"))
    parser.add_argument("--workers", type=int, default=2, choices=(1, 2, 3))
    args = parser.parse_args()
    lock = HERE / "freeze.json"
    if args.phase == "freeze":
        assert not lock.exists()
        dump(lock, identity())
        return
    assert json.loads(lock.read_bytes()) == identity()
    archive = HERE / "games.jsonl.gz"
    if args.phase == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for index, row in enumerate(pool.map(collect, TAPES), 1):
                rows.append(row)
                if index % 12 == 0:
                    print(index, "of", len(TAPES), "futures", flush=True)
        archive.write_bytes(gzip.compress(b"".join(packed(r) + b"\n" for r in rows), mtime=0))
    data = gzip.decompress(archive.read_bytes())
    rows = list(map(json.loads, data.splitlines()))
    out = {"journal_sha256": digest(data), "results": summarize(rows)}
    if args.phase == "run":
        dump(HERE / "summary.json", out)
    else:
        assert out == json.loads((HERE / "summary.json").read_bytes())
    if args.phase == "replay":
        _configure_worker()
        assert packed(collect(TAPES[0])) == packed(rows[0])
        with gzip.open(PRIOR / "games.jsonl.gz", "rt") as stream:
            reference = json.loads(stream.readline())
        for direction in DIRECTIONS:
            control = play(0, direction, False)[0]
            control.pop("trace")
            assert packed({**control, "intervention": []}) == packed(
                reference["games"][direction]["stock"]
            )
    print(json.dumps(out["results"]))


if __name__ == "__main__":
    main()
