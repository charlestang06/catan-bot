"""Run fast, resumable, paired Catan gameplay on frozen assignments."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import platform
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import asdict
from importlib.metadata import version
from itertools import islice
from multiprocessing import get_context
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter, process_time

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.destination_roads import destination_evaluator
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.race_action_effects import _key
from colonist_rl.road_award_defense import defense_evaluator
from tools.joint_strategy_match import DEFAULT_TABLE, OPPONENT_TABLES
from tools.joint_strategy_study import validate_pair
from tools.multi_plan_cross_study import _group
from tools.opening_robber_stack_study import play
from tools.race_teacher_study import _interval

ROOT = Path(__file__).resolve().parents[1]
ROLES = {"smoke": 1, "screen": 8, "confirm": 24, "benchmark": 4}
HOOKS = {"destination": destination_evaluator, "award_defense": defense_evaluator}
# Goal, recipe opening, victim selection, projected position scorers.
POLICIES = {
    "raw": ("raw", False, False, ()),
    "knight_city": ("knight_city", False, False, ()),
    "recipe": ("raw", True, False, ()),
    "victim": ("raw", False, True, ()),
    "stack": ("raw", True, True, ()),
    "roads": ("raw", False, False, ("destination",)),
    "defense": ("raw", False, False, ("award_defense",)),
    "both": ("raw", False, False, ("destination", "award_defense")),
}
_THREAD_VARS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
)


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _digest(value):
    return hashlib.sha256(_encode(value)).hexdigest()


def _source_digest():
    sources = (
        *ROOT.joinpath("src", "colonist_rl").rglob("*.py"),
        *ROOT.joinpath("tools").glob("*.py"),
        ROOT / "pyproject.toml",
        ROOT / "uv.lock",
    )
    digest = hashlib.sha256()
    for path in sorted(sources):
        digest.update(str(path.relative_to(ROOT)).encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def panel_protocol(*, boards, seats=(0, 1, 2, 3), table=DEFAULT_TABLE, arms, domain, role, independent=False):
    """Bind experiment identity separately from the number or location of workers."""
    boards, seats, arms = list(boards), list(seats), list(arms)
    if (
        not boards
        or any(type(board) is not int or board < 0 for board in boards)
        or len(set(boards)) != len(boards)
    ):
        raise ValueError("need unique nonnegative board seeds")
    if not seats or len(set(seats)) != len(seats) or not set(seats) <= {0, 1, 2, 3}:
        raise ValueError("need unique seats from 0 through 3")
    if len(arms) < 2 or len(set(arms)) != len(arms) or not set(arms) <= POLICIES.keys():
        raise ValueError("need at least two distinct supported arms")
    if table not in OPPONENT_TABLES or role not in ROLES or type(domain) is not int:
        raise ValueError("invalid opponent table, role or chance domain")
    return {
        "format": "colonist-rl.fast-paired-study-v1",
        "source_sha256": _source_digest(),
        "runtime": {
            "engine": verify_engine_installation(),
            "python": platform.python_version(),
            "platform": [platform.system(), platform.machine()],
            "packages": {name: version(name) for name in ("numpy", "torch", "gymnasium")},
            "worker_threads": 1,
        },
        "boards": boards,
        "seats": seats,
        "table": table,
        "arms": arms,
        "policies": {arm: json.loads(_encode(POLICIES[arm])) for arm in arms},
        "chance_domain": domain,
        "role": role,
        "independent": independent,
        "no_offers": True,
    }


def _write_sealed(path, payload):
    data = _encode({"sha256": _digest(payload), "payload": payload}) + b"\n"
    with NamedTemporaryFile(dir=path.parent, prefix=".pending-", delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def _read_sealed(path):
    envelope = json.loads(path.read_bytes())
    if envelope["sha256"] != _digest(envelope["payload"]):
        raise ValueError(f"artifact digest mismatch in {path}")
    return envelope["payload"]


@contextmanager
def _single_thread_environment():
    previous = {key: os.environ.get(key) for key in _THREAD_VARS}
    os.environ.update(dict.fromkeys(_THREAD_VARS, "1"))
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _configure_worker():
    import torch

    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)


def _simulations(jobs, workers):
    """Publish each assignment as it finishes, with bounded in-flight work."""
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(
            max_workers=workers, mp_context=get_context("spawn"), initializer=_configure_worker
        ) as pool,
    ):
        pending = {pool.submit(play_assignment, *job) for job in islice(jobs, workers)}
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                yield future.result()
                if job := next(jobs, None):
                    pending.add(pool.submit(play_assignment, *job))


def _split(view, choices):
    return {
        "view": observation_to_dict(view),
        "choices": [
            {"arm": name, "action": json.loads(_encode(asdict(action)))}
            for action, names in choices.items()
            for name in names
        ],
    }


def _validate_packet(protocol, board, seat, packet):
    chance = _key(board, protocol["chance_domain"], seat)
    if (
        packet["panel_sha256"] != _digest(protocol)
        or (packet["board"], packet["seat"]) != (board, seat)
        or set(packet["rows"]) != set(protocol["arms"])
    ):
        raise ValueError("case does not match the frozen protocol")
    rows = packet["rows"]
    control = rows[protocol["arms"][0]]
    for arm, row in rows.items():
        if (row["board"], row["seat"], row["table"], row["arm"], row["chance_seed"]) != (
            board,
            seat,
            protocol["table"],
            arm,
            chance,
        ):
            raise ValueError("invalid matched game identity")
        if row["winner"] not in range(4) or row["won"] is not (row["winner"] == seat):
            raise ValueError("invalid matched game outcome")
        validate_pair(control, row)


def play_assignment(protocol, board, seat, cached_control=None):
    """Play all policy variants for a board/seat, forking only at exact legal splits."""
    start = process_time()
    groups = {}
    rows = {}
    splits = []
    setup_split = []
    steps = 0
    table, domain = protocol["table"], protocol["chance_domain"]
    control = protocol["arms"][0]
    if cached_control is not None:
        rows[control] = cached_control

    for arm in protocol["arms"]:
        if arm in rows:
            continue
        goal, recipe, victim, hooks = protocol["policies"][arm]
        factories = tuple(HOOKS[name] for name in hooks)
        if protocol["independent"]:
            row = play(
                board,
                seat,
                table,
                arm,
                recipe=recipe,
                victim=victim,
                goal=goal,
                factories=factories,
                chance_domain=domain,
            )
            rows[arm] = row
            steps += row["steps"] - len(row["setup"])
        else:
            groups.setdefault(recipe, {})[arm] = (goal, victim, factories)

    def on_split(view, choices):
        splits.append(_split(view, choices))

    def on_recipe_action(view, incumbent, action):
        if not setup_split and action != incumbent:
            setup_split.append(_split(view, {incumbent: groups[False], action: groups[True]}))

    for recipe, actors in groups.items():
        games = _group(
            board,
            seat,
            table,
            recipe,
            actors,
            chance_domain=domain,
            reuse_observations=True,
            on_split=on_split,
            on_setup_focal=on_recipe_action if recipe and False in groups else None,
        )
        steps += games[0].pop("shared_engine_steps")
        rows.update((row["arm"], row) for row in games)

    packet = {
        "panel_sha256": _digest(protocol),
        "board": board,
        "seat": seat,
        "rows": json.loads(_encode(rows)),
        "first_splits": setup_split + splits,
        "cached_control": cached_control is not None,
        "engine_steps": steps,
        "cpu_seconds": process_time() - start,
    }
    _validate_packet(protocol, board, seat, packet)
    return packet


def _control_key(protocol, board, seat):
    arm = protocol["arms"][0]
    return _digest(
        {
            "format": protocol["format"],
            "source": protocol["source_sha256"],
            "runtime": protocol["runtime"],
            "role": protocol["role"],
            "board": board,
            "seat": seat,
            "table": protocol["table"],
            "chance_domain": protocol["chance_domain"],
            "no_offers": protocol["no_offers"],
            "policy": protocol["policies"][arm],
        }
    )


def _cached_row(cache, protocol, board, seat):
    if cache is None:
        return None
    key = _control_key(protocol, board, seat)
    path = cache / f"{key}.json"
    if not path.exists():
        return None
    payload = _read_sealed(path)
    if payload["key"] != key:
        raise ValueError("cached control has the wrong identity")
    return {**payload["row"], "arm": protocol["arms"][0]}


def summarize(protocol, packets):
    cases = [(board, seat) for board in protocol["boards"] for seat in protocol["seats"]]
    missing = [case for case in cases if case not in packets]
    summary = {
        "cases_completed": len(packets),
        "cases_expected": len(cases),
        "scored_games": len(packets) * len(protocol["arms"]),
        "missing_cases": missing,
        "cached_controls": sum(p["cached_control"] for p in packets.values()),
        "engine_steps": sum(p["engine_steps"] for p in packets.values()),
        "independent_post_setup_steps": sum(
            row["steps"] - len(row["setup"]) for p in packets.values() for row in p["rows"].values()
        ),
        "first_splits_captured": sum(len(p["first_splits"]) for p in packets.values()),
    }
    if missing:
        return summary
    arms = protocol["arms"]
    reference = arms[0]
    summary["wins"] = {
        arm: sum(packet["rows"][arm]["won"] for packet in packets.values()) for arm in arms
    }
    summary["comparisons"] = {}
    for arm in arms[1:]:
        deltas = {}
        changed = 0
        for case, packet in packets.items():
            left, right = packet["rows"][arm], packet["rows"][reference]
            deltas[case] = int(left["won"]) - int(right["won"])
            changed += (
                left["trace_sha256"] != right["trace_sha256"] or left["setup"] != right["setup"]
            )
        board_totals = [
            sum(deltas[board, seat] for seat in protocol["seats"]) for board in protocol["boards"]
        ]
        summary["comparisons"][arm] = {
            "control": reference,
            "wins_gained": sum(value > 0 for value in deltas.values()),
            "wins_lost": sum(value < 0 for value in deltas.values()),
            "win_rate_difference": sum(board_totals) / len(deltas),
            "games_with_changed_trace": changed,
            "board_bootstrap_95": (
                _interval(board_totals)
                if len(protocol["seats"]) == 4 and len(board_totals) >= 8
                else None
            ),
        }
    return summary


def _run(out, protocol, workers, control_cache, shard):
    manifest = out / "protocol.json"
    if manifest.exists():
        if _read_sealed(manifest) != protocol:
            raise ValueError("output directory has a different frozen protocol")
    else:
        _write_sealed(manifest, protocol)
    path = out / "cases"
    path.mkdir(exist_ok=True)

    cases = [(board, seat) for board in protocol["boards"] for seat in protocol["seats"]]
    packets = {}
    jobs = []
    for i, (board, seat) in enumerate(cases):
        case = path / f"{board}-{seat}.json"
        if case.exists():
            packet = _read_sealed(case)
            _validate_packet(protocol, board, seat, packet)
            packets[board, seat] = packet
        elif i % shard[1] == shard[0]:
            jobs.append((protocol, board, seat, _cached_row(control_cache, protocol, board, seat)))

    start = perf_counter()
    for i, packet in enumerate(_simulations(iter(jobs), workers), 1):
        board, seat = packet["board"], packet["seat"]
        _write_sealed(path / f"{board}-{seat}.json", packet)
        packets[board, seat] = packet
        if i == 1 or i % 4 == 0 or i == len(jobs):
            print(f"{len(packets)}/{len(cases)} assignments saved", flush=True)
    seconds = perf_counter() - start
    if protocol["source_sha256"] != _source_digest():
        raise ValueError("frozen gameplay source changed during run")

    if control_cache is not None:
        control_cache.mkdir(parents=True, exist_ok=True)
        for (board, seat), packet in packets.items():
            key = _control_key(protocol, board, seat)
            target = control_cache / f"{key}.json"
            if not target.exists():
                _write_sealed(target, {"key": key, "row": packet["rows"][protocol["arms"][0]]})
    report = {
        "workers": workers,
        "shard": list(shard),
        "new_cases": len(jobs),
        "worker_wall_seconds": seconds,
        "summary": summarize(protocol, packets),
    }
    _write_sealed(out / "summary.json", report)
    return report


def run_panel(out, protocol, *, workers, control_cache=None, shard=(0, 1)):
    """Resume a matching journal and seal each completed outcome before aggregation."""
    index, count = shard
    if type(workers) is not int or workers < 1 or not 0 <= index < count:
        raise ValueError("need a positive worker count and a zero-based shard index")
    if protocol["independent"] and control_cache is not None:
        raise ValueError("independent benchmark games require an empty control cache")
    if protocol["source_sha256"] != _source_digest():
        raise ValueError("frozen protocol refers to different gameplay source")

    out.mkdir(parents=True, exist_ok=True)
    with (out / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("another run owns this output directory") from error
        return _run(out, protocol, workers, control_cache, shard)


def _parse_shard(value):
    try:
        index, count = (int(part) for part in value.split("/"))
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected zero-based INDEX/COUNT") from error
    if not 0 <= index < count:
        raise argparse.ArgumentTypeError("shard index must be between 0 and COUNT-1")
    return index, count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--board-start", type=int, required=True)
    parser.add_argument("--boards", type=int)
    parser.add_argument("--role", choices=ROLES, default="screen")
    parser.add_argument("--table", choices=OPPONENT_TABLES, default=DEFAULT_TABLE)
    parser.add_argument("--arms", nargs="+", choices=POLICIES, default=("raw", "victim"))
    parser.add_argument("--domain", type=int, default=208)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--control-cache", type=Path)
    parser.add_argument("--independent", action="store_true")
    parser.add_argument("--shard", type=_parse_shard, default=(0, 1))
    args = parser.parse_args()
    count = ROLES[args.role] if args.boards is None else args.boards
    protocol = panel_protocol(
        boards=range(args.board_start, args.board_start + count),
        table=args.table,
        arms=args.arms,
        domain=args.domain,
        role=args.role,
        independent=args.independent,
    )
    report = run_panel(
        args.out,
        protocol,
        workers=args.workers,
        control_cache=args.control_cache,
        shard=args.shard,
    )
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
