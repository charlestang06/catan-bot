"""Register the complete-game panel and collect blind stock and priced baselines."""

import argparse
import gzip
import importlib.util
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
STUDIES = HERE.parents[1]
BASE = "1b6089fc1e83c3ed440fefee145a60e9a025bbeb"
DOMAIN = 998612
COUNT = 128


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


old = load("released_waiting_cost_arena", STUDIES / "waiting-cost-pricer/arena/run.py")
arena = old.arena
sha, encode, dump = arena.sha, arena.encode, arena.dump


def historical_layouts(obj):
    if isinstance(obj, list):
        for v in obj:
            yield from historical_layouts(v)
    if isinstance(obj, dict):
        digest = obj.get("layout")
        if isinstance(digest, str) and len(digest) == 64:
            yield digest
        for v in obj.values():
            yield from historical_layouts(v)


def freeze_schedule():
    path = HERE / "schedule.json"
    if path.exists():
        raise FileExistsError(path)
    previous, source_counts = arena.previous_layouts(), {}
    paths = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", BASE, "docs/experiments"], cwd=ROOT, text=True
    ).splitlines()
    for name in paths:
        if not name.endswith(("/freeze.json", "/boards.json")):
            continue
        data = subprocess.check_output(["git", "show", BASE + ":" + name], cwd=ROOT)
        layouts = set(historical_layouts(json.loads(data)))
        if layouts:
            previous.update(layouts)
            source_counts[name] = len(layouts)
    env = old.corrected_game()
    for start, count in ((997431000, 48), (999243000, 128)):
        previous.update(arena.layout(env.reset(start + i).board) for i in range(count))
    slots = []
    for i in range(COUNT):
        board, seat = DOMAIN * 1000 + i, i // 2 % 4
        layout = arena.layout(env.reset(board).board)
        slots.append(
            {
                "board": board,
                "seat": seat,
                "field": arena.FIELDS[i % 2],
                "chance": arena._key(board, DOMAIN, seat),
                "layout": layout,
            }
        )
    fresh = {s["layout"] for s in slots}
    assert len(fresh) == COUNT and not fresh.intersection(previous)
    prior_path = STUDIES / "waiting-cost-pricer/arena/freeze.json"
    assert old.sources() == json.loads(prior_path.read_bytes())["sources"]
    dump(
        path,
        {
            "baseline_revision": BASE,
            "baseline_runner_sha256": sha(Path(__file__).read_bytes()),
            "protocol_sha256": sha((HERE / "PROTOCOL.md").read_bytes()),
            "original_engine_and_game_source_lock": sha(prior_path.read_bytes()),
            "historical_manifests_layout_counts": source_counts,
            "excluded_unique_layouts": len(previous),
            "schedule": slots,
        },
    )
    return slots


def schedule():
    record = json.loads((HERE / "schedule.json").read_bytes())
    assert record["baseline_runner_sha256"] == sha(Path(__file__).read_bytes())
    assert record["protocol_sha256"] == sha((HERE / "PROTOCOL.md").read_bytes())
    prior = STUDIES / "waiting-cost-pricer/arena/freeze.json"
    assert sha(prior.read_bytes()) == record["original_engine_and_game_source_lock"]
    assert old.sources() == json.loads(prior.read_bytes())["sources"]
    return record["schedule"]


class JournalPlayer:
    def __init__(self, policy):
        self.policy = policy

    def __getattr__(self, name):
        return getattr(self.policy, name)

    @property
    def decisions(self):
        record = self.policy.waiting_cost_decision
        return [record] if old.buys_card(record) else []

    @property
    def stats(self):
        return {"fired": len(self.decisions)}


def play(slot, policy=None):
    awards, draws = [], []
    seat = slot["seat"]

    class ObservableAwards(arena.ChanceTape):
        def step(self, driver, view, action):
            draw = action.kind == "BUY_DEVELOPMENT_CARD" and seat == view.player_id
            if draw:
                deck = driver.env.game.state.development_listdeck
                face, size = deck[-1], len(deck)
            result = super().step(driver, view, action)
            if draw:
                assert len(driver.env.game.state.development_listdeck) == size - 1
                draws.append([view.context.version, view.context.turn_number, face])
            if action.kind == "PLAY_KNIGHT_CARD" or result.terminated:
                owners = [p for p in result.observation.players if p.has_largest_army]
                assert len(owners) <= 1
                holder = owners[0].player_id if owners else None
                prior = awards[-1][2] if awards else None
                if prior != holder:
                    assert action.kind == "PLAY_KNIGHT_CARD" and holder == view.player_id
                    awards.append(
                        [
                            view.context.version,
                            view.context.turn_number,
                            holder,
                            owners[0].played_knights,
                        ]
                    )
            return result

    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = lambda: JournalPlayer(policy)
    with (
        patch.dict(sys.modules, {"candidate": shim}),
        patch.object(arena, "ChanceTape", ObservableAwards),
    ):
        game, events = arena.run_game(slot, "stock" if policy is None else "challenger")
    game.pop("stats", None)
    game.pop("decisions", None)
    assert sha(encode(events)) == game["trace"]
    game.update(army_transfers=awards, focal_draws=draws)
    return game, events, policy.waiting_cost_decision if policy is not None else None


def read_base(cache_dir, slot):
    path = cache_dir / f"{slot['board']}.json.gz"
    data = json.loads(gzip.decompress(path.read_bytes()))
    assert data["slot"] == slot
    return data


def baseline(slot, cache_dir):
    stock = play(slot)
    priced = play(slot, PlannerPolicy(waiting_cost=True))
    old.validate_intervention(stock[1], priced[1], priced[2])
    data = {"slot": slot, "stock": stock, "priced": priced}
    dest = cache_dir / f"{slot['board']}.json.gz"
    temp = dest.with_suffix(".tmp")
    temp.write_bytes(gzip.compress(encode(data), compresslevel=2, mtime=0))
    temp.replace(dest)
    return slot["board"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("schedule", "collect"))
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=3)
    args = parser.parse_args()
    if args.mode == "schedule":
        freeze_schedule()
        print("Locked schedule", sha((HERE / "schedule.json").read_bytes()))
        return
    slots = schedule()
    if not args.work_dir:
        parser.error("collect requires --work-dir")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    write_slot = partial(baseline, cache_dir=args.work_dir)
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
    ):
        for i, _ in enumerate(pool.map(write_slot, slots), 1):
            if i % 16 == 0:
                print("Completed blind baselines", i, "of", len(slots), flush=True)


if __name__ == "__main__":
    main()
