"""Pre-routed sensitivity with every pivot policy starting at Knight/city."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

from colonist_rl.midgame_router import MidgameModel, MidgameRouter
from colonist_rl.race_action_effects import _key
from tools.joint_strategy_study import SCHEDULE, _game, _source_binding, validate_pair
from tools.race_teacher_study import _interval
from tools.turn_win_study import _write

ROOT = Path(__file__).resolve().parents[1]
FACTORIAL = Path("/private/tmp/ctn-race-ssl/runs/joint-strategy/factorial")
MODEL = Path("/private/tmp/ctn-joint-pivot/runs/joint-strategy/pivot/frozen.json")
MODEL_SHA256 = "85e9a961691197925b571625e9364f043baaf27cbbc5f5a72f8d37051e7d081b"


class FixedStart:
    def choose_setup(self, _view):
        return "knight_city"


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sources():
    names = (
        "src/colonist_rl/midgame_router.py",
        "tools/race_teacher_study.py",
        str(Path(__file__).relative_to(ROOT)),
    )
    return {**_source_binding(), **{name: _digest(ROOT / name) for name in names}}


def _run_job(job):
    board, seat, table, control, pivot_model = job
    game = _game(board, seat, table, "raw_pivot", (FixedStart(), pivot_model, MidgameRouter))
    game = json.loads(json.dumps({**game, "arm": "knight_pivot"}))
    if any(
        game[k] != control[k]
        for k in ("board", "seat", "table", "chance_seed", "setup", "initial_goal")
    ):
        raise ValueError("sensitivity and matched Knight/city control must share setup and chance")
    no_switch = game["pivot"]["switch_count"] == 0
    validate_pair(control, game, identity=no_switch)
    if no_switch and any(
        game[k] != control[k] for k in ("rolls", "focal_vp", "won", "focal_actions")
    ):
        raise ValueError("an unswitched actor must reproduce the full trace and terminal score")
    return {"control": control, "knight_pivot": game}


def _controls(root):
    protocol = root / "protocol.json"
    design = json.loads(protocol.read_bytes())
    if design["schedule"] != [list(assignment) for assignment in SCHEDULE]:
        raise ValueError("control schedule differs from the frozen factorial")
    if design["sources"] != _source_binding():
        raise ValueError("control source binding differs from the frozen factorial")
    packets, digests = {}, {"protocol.json": _digest(protocol)}
    for board, seat, table in SCHEDULE:
        name = f"controls/{board}-{seat}.json"
        path = root / name
        rows = json.loads(path.read_bytes())
        control = [row for row in rows if row["arm"] == "raw_knight"]
        if len(control) != 1:
            raise ValueError("need the one original fixed Knight/city control")
        row = control[0]
        if (row["board"], row["seat"], row["table"], row["chance_seed"]) != (
            board,
            seat,
            table,
            _key(board, 100, seat),
        ) or (row["initial_goal"] != "knight_city" or row["changed_first_settlement"]):
            raise ValueError("fixed control has unexpected seed, setup, or goal")
        packets[board, seat, table] = row
        digests[name] = _digest(path)
    return packets, digests


def summarize(pairs):
    indexed = {
        (p["control"]["board"], p["control"]["seat"], p["control"]["table"]): p for p in pairs
    }
    if len(pairs) != len(SCHEDULE) or set(indexed) != set(SCHEDULE):
        raise ValueError("need one sensitivity match for every factorial control")
    result = {}
    for group in ("combined", "heuristics", "mixed"):
        selected = {key: value for key, value in indexed.items() if group in ("combined", key[2])}
        flips = {"gain": [], "loss": []}
        board_deltas = {}
        switches = []
        directions = Counter()
        reasons = Counter()
        for (board, seat, table), pair in selected.items():
            control, game = (pair[arm] for arm in ("control", "knight_pivot"))
            if game["won"] != control["won"]:
                flips["gain" if game["won"] else "loss"].append([board, seat, table])
            board_deltas.setdefault(board, []).append(int(game["won"]) - int(control["won"]))
            switches.append(game["pivot"]["switch_count"])
            for row in game["pivot"]["checks"]:
                reasons[row["reason"]] += 1
                if row["reason"] == "switch":
                    directions[f"{row['prior_goal']} -> {row['active_goal']}"] += 1
        deltas = [sum(v) for _, v in sorted(board_deltas.items())]
        result[group] = {
            "boards": sorted(board_deltas),
            "games_per_arm": len(selected),
            "wins": {
                arm: sum(pair[arm]["won"] for pair in selected.values())
                for arm in ("control", "knight_pivot")
            },
            "mean_final_vp": {
                arm: mean(pair[arm]["focal_vp"] for pair in selected.values())
                for arm in ("control", "knight_pivot")
            },
            "paired_win_difference": sum(deltas) / len(selected),
            "board_win_bootstrap_95": _interval(deltas),
            "board_win_deltas": deltas,
            "flips": flips,
            "switches": sum(switches),
            "games_with_switch": sum(count > 0 for count in switches),
            "switch_directions": directions,
            "checks": reasons,
        }
    return result


def run(out, control_dir, model_path, workers):
    if _digest(model_path) != MODEL_SHA256:
        raise ValueError("unexpected frozen pivot model bytes")
    controls, control_digests = _controls(control_dir)
    sources = _sources()
    out.mkdir(parents=True, exist_ok=False)
    snapshot = out / "frozen-pivot.json"
    snapshot.write_bytes(model_path.read_bytes())
    if _digest(snapshot) != MODEL_SHA256:
        raise ValueError("pivot model changed before creating the frozen snapshot")
    pivot_model = MidgameModel.load(snapshot)
    _write(
        out / "protocol.json",
        {
            "schedule": SCHEDULE,
            "control_packet_sha256": control_digests,
            "source_commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "source_sha256": sources,
            "model_sha256": MODEL_SHA256,
            "workers": workers,
            "placement": "raw",
            "initial_goal": "knight_city",
        },
    )
    pairs, receipts = [], {}
    jobs = ((*key, controls[key], pivot_model) for key in SCHEDULE)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for pair in pool.map(_run_job, jobs):
            row = pair["control"]
            name = f"{row['board']}-{row['seat']}.json"
            _write(out / name, pair)
            receipts[name] = _digest(out / name)
            pairs.append(pair)
            if len(pairs) % 8 == 0:
                print(f"{len(pairs)}/{len(SCHEDULE)} matched assignments complete", flush=True)
    if source_drift := [name for name, digest in sources.items() if _digest(ROOT / name) != digest]:
        raise ValueError(f"frozen sensitivity sources changed: {source_drift}")
    if _digest(snapshot) != MODEL_SHA256 or _digest(model_path) != MODEL_SHA256:
        raise ValueError("frozen pivot bytes changed")
    if any(_digest(control_dir / name) != digest for name, digest in control_digests.items()):
        raise ValueError("archived factorial control file changed during sensitivity")
    _write(out / "result.json", {"groups": summarize(pairs), "packet_sha256": receipts})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/joint-strategy/knight-start"))
    parser.add_argument("--factorial", type=Path, default=FACTORIAL)
    parser.add_argument("--model", type=Path, default=MODEL)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    run(args.out, args.factorial, args.model, args.workers)


if __name__ == "__main__":
    main()
