"""Gather independent waiting-cost positions and replay prespecified paired purchases."""

import argparse
import gzip
import hashlib
import importlib.util
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from colonist_rl.adapters.observation_io import view_from_dict
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1]
DOMAIN = 997786
N_BOARDS = 384


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


matched = load(STUDY / "forks/study.py", "waiting_position_pairs")
parent = matched.parent
encode, sha, dump = matched.encode, matched.sha, matched.dump
FIELDS = parent.FIELDS
ARMS = parent.ARMS


def sources():
    baseline = json.loads((STUDY / "forks/freeze.json").read_bytes())["identity"]
    if matched.identities() != baseline:
        raise ValueError("Engine or frozen waiting-cost fork sources have changed")
    return {
        "archive_fork_lock": sha((STUDY / "forks/freeze.json").read_bytes()),
        "script": sha(Path(__file__).read_bytes()),
        "protocol": sha((HERE / "PROTOCOL.md").read_bytes()),
        "price": baseline["game_sources"]["src/colonist_rl/planner/waiting_cost.py"],
    }


def layout_fields(data):
    if isinstance(data, dict):
        if "layout" in data and isinstance(data["layout"], str):
            yield data["layout"]
        for v in data.values():
            yield from layout_fields(v)
    elif isinstance(data, list):
        for v in data:
            yield from layout_fields(v)


def register():
    dest = HERE / "freeze.json"
    if dest.exists():
        raise FileExistsError(dest)
    arena = parent.arena
    env, layout = arena["corrected_game"](), arena["layout"]
    seen = arena["previous_layouts"]()
    seen.update(layout(env.reset(997431000 + i).board) for i in range(48))
    overlap_checks = {}
    for manifest in sorted(STUDY.parent.rglob("freeze.json")):
        if manifest.is_relative_to(HERE):
            continue
        raw = manifest.read_bytes()
        layouts = set(layout_fields(json.loads(raw)))
        if layouts:
            seen.update(layouts)
            overlap_checks[str(manifest.relative_to(STUDY.parent))] = sha(raw)
    slots = []
    for i in range(N_BOARDS):
        board = DOMAIN * 1000 + i
        seat = i // 2 % 4
        slots.append(
            {
                "board": board,
                "seat": seat,
                "field": FIELDS[i % 2],
                "layout": layout(env.reset(board).board),
                "chance": arena["_key"](board, DOMAIN, seat),
            }
        )
    layouts = {slot["layout"] for slot in slots}
    assert len(layouts) == N_BOARDS and not seen.intersection(layouts)
    dump(
        dest,
        {
            "sources": sources(),
            "excluded_physical_layouts": len(seen),
            "checked_manifests": overlap_checks,
            "schedule": slots,
        },
    )
    print("Registered", sha(dest.read_bytes()), flush=True)


def write_rows(path, rows):
    data = b"".join(encode(row) + b"\n" for row in rows)
    path.write_bytes(gzip.compress(data, mtime=0))
    return sha(data)


def read_rows(path):
    raw = gzip.decompress(path.read_bytes())
    return list(map(json.loads, raw.splitlines())), sha(raw)


def capture(slot):
    # Reuse the exact archived stopping rule. It calls its continuation hook
    # for both legal alternatives without changing the root or the live actor.
    checkpoint = {}

    def save(driver, focal, seed, purchase, target):
        checkpoint[purchase.kind] = purchase
        checkpoint["state"] = driver, focal

    with patch.object(parent, "DOMAIN", DOMAIN), patch.object(parent, "continuation", save):
        row = parent.collect(slot)
    row.pop("futures")
    if "observation" in row:
        view = view_from_dict(row["observation"])
        row["price"] = matched.price(view, row["target"])
        assert row["price"] is not None and view.player_id == slot["seat"]
    return row, checkpoint


def screen(slot):
    return capture(slot)[0]


def selection(rows):
    eligible = [r for r in rows if "price" in r]
    selected = {r["board"]: 16 for r in eligible if r["price"]["buy_card"]}
    for field in FIELDS:
        controls = [r for r in eligible if r["field"] == field and not r["price"]["buy_card"]]

        def key(row):
            board = row["board"]
            return hashlib.sha256(f"{DOMAIN} control {board}".encode()).digest(), board

        for row in sorted(controls, key=key)[:12]:
            selected[row["board"]] = 8
    return [
        {"board": r["board"], "pairs": selected[r["board"]]} for r in rows if r["board"] in selected
    ]


def fork(assignment):
    slot, original, count = assignment
    row, checkpoint = capture(slot)
    assert encode(row) == encode(original)
    driver, focal = checkpoint["state"]
    futures = []
    for i in range(count):
        seed = parent.arena["_key"](DOMAIN, slot["board"], slot["seat"], i, 1)
        future = {"seed": seed}
        for arm, kind in zip(ARMS, (parent.SETTLE, parent.CARD), strict=True):
            future[arm] = matched.continuation(driver, focal, seed, checkpoint[kind], row["target"])
        futures.append(future)
    return {"board": row["board"], "futures": futures}


def run_pool(fn, args, workers):
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(workers, initializer=_configure_worker) as pool,
    ):
        output = []
        for i, result in enumerate(pool.map(fn, args), 1):
            output.append(result)
            if i % (48 if fn is screen else 5) == 0 or i == len(args):
                print(fn.__name__, i, "of", len(args), flush=True)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "screen", "fork", "score", "replay"))
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=3)
    args = parser.parse_args()
    if args.phase == "lock":
        return register()
    lock = json.loads((HERE / "freeze.json").read_bytes())
    assert lock["sources"] == sources()
    slots = lock["schedule"]
    assert len(slots) == N_BOARDS
    archive = HERE / "screen.jsonl.gz"
    sample = HERE / "selection.json"
    if args.phase == "screen":
        rows = run_pool(screen, slots, args.workers)
        digest = write_rows(archive, rows)
        dump(sample, {"screen_sha256": digest, "selected": selection(rows)})
    rows, raw = read_rows(archive)
    for row, slot in zip(rows, slots, strict=True):
        assert all(row[k] == v for k, v in slot.items())
        if "price" not in row:
            assert row["points"][row["winner"]] >= 10
    selected = json.loads(sample.read_bytes())
    assert selected == {"screen_sha256": raw, "selected": selection(rows)}
    if args.phase == "screen":
        return print(
            "Selected", len(selected["selected"]), "eligible", sum("price" in r for r in rows)
        )
    board_map = {r["board"]: (s, r) for s, r in zip(slots, rows, strict=True)}
    tasks = [(*board_map[r["board"]], r["pairs"]) for r in selected["selected"]]
    archive = HERE / "pairs.jsonl.gz"
    if args.phase == "fork":
        write_rows(archive, run_pool(fork, tasks, args.workers))
    pairs, pair_sha = read_rows(archive)
    if args.phase == "replay":
        _configure_worker()
        for choose_card in (True, False):
            for recorded, task in zip(pairs, tasks, strict=True):
                if task[1]["price"]["buy_card"] == choose_card:
                    assert encode(fork(task)) == encode(recorded)
                    print("Replayed", recorded["board"], task[2], "paired futures", flush=True)
                    break
    for recorded, (slot, _, count) in zip(pairs, tasks, strict=True):
        assert recorded["board"] == slot["board"] and len(recorded["futures"]) == count
    print("Verified", len(pairs), "forked positions.", pair_sha, flush=True)


if __name__ == "__main__":
    main()
