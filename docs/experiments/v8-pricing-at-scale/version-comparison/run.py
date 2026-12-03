"""Run released v7 on the frozen protected-v8 comparison boards."""

import argparse
import gzip
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("V8_PRICING_REPO", HERE.parents[3])).resolve()
PRICING = ROOT / "docs/experiments/v8-pricing-at-scale"
RELEASE = "a691c401256c738205284ade398be7f0abc2c775"
POLICY = "src/colonist_rl/planner/policy.py"
POLICY_SHA = "c8f61242503d9ad0ff4e2db1b76d03920c2360fed036071be1e013935d8cf54c"
LOCK_SHA = "0419522b8c19f33ea23ae31e3c13971e252c6cc5515d8b0321f49757b0b2d8ea"
sys.path.insert(0, str(ROOT))

spec = importlib.util.spec_from_file_location("parent_price_study", PRICING / "run.py")
parent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parent)
harness = parent.harness

source = subprocess.check_output(["git", "show", f"{RELEASE}:{POLICY}"], cwd=ROOT)
assert parent.sha(source) == POLICY_SHA
release = ModuleType("colonist_rl.planner._reference_v7")
sys.modules[release.__name__] = release
exec(compile(source, f"{RELEASE}:{POLICY}", "exec"), release.__dict__)  # noqa: S102
assert release.PlannerPolicy().identity == "public-planner-v7"
assert release.PlannerPolicy().trade_identity == "protected-pricing-v1"
assert release.PlannerPolicy()._bank_settlement is None


class ObservedV7(release.PlannerPolicy):
    def __init__(self):
        super().__init__()
        self.menus = []

    def act(self, view):
        decision = super().act(view)
        # No observation is handed back to the acting policy or simulator.
        if 7 <= view.own_victory_points <= 9:
            root = any(action.kind == "PLAY_ROAD_BUILDING" for action in view.legal_actions)
            continuation = view.context.free_roads and view.context.actor == view.player_id
            if root or continuation:
                route = harness.find_road_building_finish(view)
                self.menus.append({
                    "version": view.context.version,
                    "turn": view.context.turn_number,
                    "rolled": view.context.has_rolled,
                    "vp": view.own_victory_points,
                    "menu": "card" if root else "continuation",
                    "v7": asdict(decision),
                    "winning_route": [asdict(a) for a in route] if route else None,
                })
        return decision


class ReleaseAudit:
    def __init__(self):
        self.policy = ObservedV7()
        self.windows = []
        self.protected = Counter()

    def propose(self, view):
        self.windows.append(view.context.turn_number)
        return self.policy.propose(view)


def play(index):
    audit = ReleaseAudit()
    original_audit, original_tape = harness.PriceAudit, harness.ChanceTape
    terminal = {}
    roll_actors = {}

    class Tape(original_tape):
        def step(self, driver, view, action):
            result = super().step(driver, view, action)
            if action.kind == "ROLL":
                roll_actors[view.context.turn_number] = view.player_id
            if result.terminated:
                terminal.update(turn=view.context.turn_number, actor=view.player_id,
                                rolled=view.context.has_rolled, action=asdict(action),
                                version=view.context.version)
            return result

    harness.PriceAudit = lambda learned: audit
    harness.ChanceTape = Tape
    try:
        game = harness.play(index, False)
    finally:
        harness.PriceAudit, harness.ChanceTape = original_audit, original_tape
    assert terminal["actor"] == game["winner"]
    assert {t for t, _ in game["rolls"]} == set(roll_actors)
    first_turn, first_roller = min(roll_actors.items())
    assert all(actor == (first_roller + turn - first_turn) % 4 for turn, actor in roll_actors.items())
    assert terminal["actor"] == (first_roller + terminal["turn"] - first_turn) % 4
    return {
        "board": parent.DOMAIN * 1000 + index, "field": parent.FIELDS[index % 2],
        "seat": index // 2 % 4, "v7": game, "terminal": terminal,
        "first_roll": [first_turn, first_roller], "opportunities": audit.policy.menus,
    }


def read_schedule():
    raw = (PRICING / "freeze.json").read_bytes()
    assert parent.sha(raw) == LOCK_SHA
    lock = json.loads(raw)
    assert len(lock["schedule"]) == 256 and lock["chance_domain"] == 986754
    return lock


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("freeze", "play", "replay"))
    parser.add_argument("--cache", type=Path, default=ROOT / "runs/v8-version-comparison")
    args = parser.parse_args()
    lock = read_schedule()
    receipt = {
        "parent_freeze_sha256": LOCK_SHA, "released_focal_git_commit": RELEASE,
        "released_focal_source_sha256": POLICY_SHA,
        "runner_sha256": parent.sha(Path(__file__).read_bytes()),
        "protocol_sha256": parent.sha((HERE / "PROTOCOL.md").read_bytes()),
        "engine": harness.verify_engine_installation(),
    }
    if args.phase == "freeze":
        assert not (HERE / "freeze.json").exists()
        # The archived v7 planner's transitive gameplay dependencies are unchanged.
        changed = subprocess.check_output(["git", "diff", "--name-only", RELEASE, "--", "src/colonist_rl/planner", "tools"], cwd=ROOT).decode().splitlines()
        allowed = [POLICY, "src/colonist_rl/planner/learned_trade.py"]
        assert all(p in allowed for p in changed), changed
        (HERE / "freeze.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print("Locked 256 assignments for released v7", flush=True)
        return
    assert receipt == json.loads((HERE / "freeze.json").read_bytes())
    assert all(lock[k] == v for k, v in parent.runtime().items()), "parent source or runtime drift"
    cases = args.cache / LOCK_SHA
    if args.phase == "replay":
        harness._configure_worker()
        rows = list(map(json.loads, gzip.decompress((HERE / "v7-games.jsonl.gz").read_bytes()).splitlines()))
        for i in (0, 1):
            assert parent.encode(play(i)) == parent.encode(rows[i])
        (HERE / "replay-check.json").write_text(json.dumps({"boards": [r["board"] for r in rows[:2]], "agreed": True}, indent=2) + "\n")
        return
    cases.mkdir(parents=True, exist_ok=True)
    todo = [i for i, row in enumerate(lock["schedule"]) if not (cases / f"{row['board']}.json").exists()]
    with harness._single_thread_environment(), ProcessPoolExecutor(2, initializer=harness._configure_worker) as pool:
        futures = {pool.submit(play, i): i for i in todo}
        for n, future in enumerate(as_completed(futures), 1):
            row, i = future.result(), futures[future]
            assert all(row[k] == lock["schedule"][i][k] for k in ("board", "field", "seat"))
            case = cases / f"{row['board']}.json"
            tmp = case.with_suffix(".tmp")
            tmp.write_bytes(parent.encode(row))
            os.replace(tmp, case)
            if n % 16 == 0:
                print(f"Finished {256 - len(todo) + n}/256 released v7 games", flush=True)
    data = b"".join((cases / f"{row['board']}.json").read_bytes() + b"\n" for row in lock["schedule"])
    (HERE / "v7-games.jsonl.gz").write_bytes(gzip.compress(data, mtime=0))
    print("Wrote released v7 journal", hashlib.sha256(data).hexdigest(), flush=True)


if __name__ == "__main__":
    main()
