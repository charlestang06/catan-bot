"""Independently confirm and score four previously screened v8 opening overrides."""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from colonist_rl.engine_identity import verify_engine_installation
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.hexn_openings import (
    HELDOUT_DOMAIN,
    Settings,
    _confirm_override,
    _paired_rollouts,
    _planning_root,
    setup_stage,
)

ARCHIVE = Path("docs/experiments/hexn-reproduction/search-v8-match.json")
ARCHIVE_SHA256 = "4bc77d21108e2061924b1f717d8e2f882b5b2c5a7849587b69b20998a6f4c0a6"
ROOTS = CONFIRM_WORLDS = HELDOUT_WORLDS = 4


def disagreement_roots(archive):
    """Take the first override on each of four distinct boards, using screening decisions only."""
    selected, boards = [], set()
    for row in sorted(archive["assignments"], key=lambda r: (r["board"], r["seat"])):
        board, seat = row["board"], row["seat"]
        if board in boards:
            continue
        setup = row["search"]["setup"]
        positions = [
            i for i, (p, kind, _) in enumerate(setup) if p == seat and kind == "BUILD_SETTLEMENT"
        ]
        for d in sorted(row["decisions"], key=lambda r: r["stage"]):
            stage = d["stage"]
            if d["selected_site"] == d["candidate_sites"][0]:
                continue
            index = positions[stage - 1]
            if setup[index][2] != d["selected_site"]:
                raise ValueError("stored override does not match public setup")
            selected.append((board, seat, setup[:index], d))
            boards.add(board)
            break
        if len(boards) == ROOTS:
            break
    if len(selected) != ROOTS:
        raise ValueError("need four distinct boards with screening overrides")
    return selected


def recheck(job):
    board, seat, prefix, screen, settings = job
    # During setup the private deck has no bearing on the observer's view.
    # This reconstruction supplies the legal menu; each continuation draws its own world.
    driver, actor, _ = _planning_root(board, seat, settings.table, prefix, 0)
    view = driver.view
    if setup_stage(view) != screen["stage"]:
        raise ValueError("archive root stage mismatch")
    menu = {a.target: a for a in view.legal_actions}
    stock, alternate = (menu[site] for site in screen["candidate_sites"])
    if actor.act(view) != stock or alternate.target != screen["selected_site"]:
        raise ValueError("reconstructed stock move or archived challenger disagrees with screen")
    confirmed, confirmation = _confirm_override(board, view, prefix, stock, alternate, settings)
    heldout = _paired_rollouts(
        board,
        view,
        prefix,
        (stock, alternate),
        settings,
        domain=HELDOUT_DOMAIN,
        worlds=HELDOUT_WORLDS,
    )
    wins = heldout["focal_wins"]
    return {
        "board": board,
        "seat": seat,
        "stage": screen["stage"],
        "candidate_sites": screen["candidate_sites"],
        "screen": {"worlds": screen["worlds"], "focal_wins": screen["focal_wins"]},
        "confirmation": confirmation,
        "heldout": heldout,
        "confirmed_site": confirmed.target,
        "heldout_wins": {
            "stock": wins[0],
            "original_search": wins[1],
            "confirmed_search": wins[1] if confirmed == alternate else wins[0],
        },
    }


def summarize(rows, archive):
    used = {r["evaluation_seed"] for r in archive["assignments"]}
    for assignment in archive["assignments"]:
        for decision in assignment["decisions"]:
            used.update(w["world_seed"] for w in decision["worlds"])
    games = 0
    for row in rows:
        for block in (row["confirmation"], row["heldout"]):
            for world in block["worlds"]:
                if world["world_seed"] in used:
                    raise ValueError("world used in multiple roles")
                used.add(world["world_seed"])
                games += len(world["winners"])
    return {
        "previous_overrides": len(rows),
        "passed_confirmation": sum(r["confirmed_site"] != r["candidate_sites"][0] for r in rows),
        "new_terminal_continuations": games,
        "heldout_worlds": sum(len(r["heldout"]["worlds"]) for r in rows),
        "heldout_focal_wins": {
            arm: sum(r["heldout_wins"][arm] for r in rows)
            for arm in ("stock", "original_search", "confirmed_search")
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    raw = args.archive.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != ARCHIVE_SHA256:
        parser.error("input differs from the archived v8 screening panel")
    source = json.loads(raw)
    settings = Settings(**source["settings"], confirm_worlds=CONFIRM_WORLDS)
    jobs = [(*root, settings) for root in disagreement_roots(source)]
    if args.workers == 1:
        rows = list(map(recheck, jobs))
    else:
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(
                max_workers=min(args.workers, len(jobs)), initializer=_configure_worker
            ) as pool,
        ):
            rows = list(pool.map(recheck, jobs))
    report = {
        "archive_sha256": digest,
        "engine": verify_engine_installation(),
        "design": "First archived two-world override per board in board, seat, stage order; first four distinct boards. Four fresh confirmation worlds; retain the override at two or more net focal wins. Four separate evaluation worlds at each same root. All seats continue with stock v8.",
        "summary": summarize(rows, source),
        "roots": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps(report["summary"]))


if __name__ == "__main__":
    main()
