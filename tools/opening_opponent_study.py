"""Held-out setup agreement and matched full games for the opening opponent pool."""

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

from colonist_rl.native_opponents import verify_native_installation
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.race_action_effects import _key
from tools.catan_wave_mixed_study import MIXED_ORDERS, PortfolioOpponent
from tools.joint_strategy_match import SETUP_PROMPTS, ChanceTape, finish_game, new_match
from tools.opening_opponent_pool import PROFILES, DraftOpponent
from tools.race_teacher_study import _interval
from tools.turn_win_study import _action, _step, _write


def match(board, seat, lineup, protocol):
    driver = new_match(board, seat, "mixed")
    order = MIXED_ORDERS[(4 * board + seat) % len(MIXED_ORDERS)]
    if lineup != "mixed":
        roles = protocol["lineups"][lineup]
        shift = (board + seat) % 3
        order = roles[shift:] + roles[:shift]
        for offset, profile in enumerate(order, 1):
            player = (seat + offset) % 4
            if profile in PROFILES:
                driver.policies[player] = DraftOpponent(profile)
            elif profile == "heuristic":
                driver.policies[player] = HeuristicPolicy(board + player)
            else:
                raise ValueError(f"Unknown lineup profile {profile}")
    return driver, order


def setup(driver, focal, *, audit_board=None):
    rows = []
    while (view := driver.view).context.kind in SETUP_PROMPTS:
        actor = view.player_id
        policy = focal if actor == driver.learner else driver.policies[actor]
        action = _action(view, policy.act(view))
        row = {
            "player": actor,
            "version": view.context.version,
            "prompt": view.context.kind,
            "target": action.target,
        }
        if audit_board is not None and actor != driver.learner:
            policies = {
                "heuristic": HeuristicPolicy(audit_board + actor),
                "finish": PortfolioOpponent("finish"),
                "expansion": PortfolioOpponent("expansion"),
                **{profile: DraftOpponent(profile) for profile in PROFILES},
            }
            row["legal_targets"] = [a.target for a in view.legal_actions]
            row["choices"] = {
                name: _action(view, candidate.act(view)).target
                for name, candidate in policies.items()
            }
            row["ports"] = sorted({v for port in view.board.ports for v in port.vertices})
        result = _step(driver, action)
        if result.terminated or result.truncated:
            raise ValueError("Unexpected terminal setup")
        rows.append(row)
    if len(rows) != 16:
        raise ValueError("Expected 16 setup decisions")
    return rows


def run_case(job):
    phase, board, seat, lineup, arm, protocol, directory, fingerprint = job
    path = directory / f"{board}-{seat}-{lineup}-{arm}.json"
    if path.exists():
        row = json.loads(path.read_text())
        if row["fingerprint"] != fingerprint:
            raise ValueError(f"Source or protocol changed for {path}")
        return row
    driver, order = match(board, seat, lineup, protocol)
    focal = PublicTurnPlannerPolicy() if arm == "raw" else DraftOpponent(arm)
    row = {
        "board": board,
        "seat": seat,
        "lineup": lineup,
        "arm": arm,
        "roles": order,
        "fingerprint": fingerprint,
        "backend": driver.env.backend_version,
    }
    row["setup"] = setup(driver, focal, audit_board=board if phase == "audit" else None)
    if phase != "audit":
        seed = _key(protocol["chance_domain"], board, seat)
        row["chance_seed"] = seed
        row.update(finish_game(driver, focal, ChanceTape(seed, driver, reuse_observations=True)))
    temporary = path.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    _write(temporary, row)
    temporary.replace(path)
    return row


def audit_summary(rows):
    result = {}
    for prompt in sorted(SETUP_PROMPTS):
        menus = [
            menu
            for row in rows
            for menu in row["setup"]
            if menu["prompt"] == prompt and "choices" in menu
        ]
        open_menus = [menu for menu in menus if len(menu["legal_targets"]) > 1]
        roles = sorted(menus[0]["choices"])
        result[prompt] = {
            "menus": len(menus),
            "non_forced": len(open_menus),
            "pairwise_agreement_all": pair_agreements(menus, roles),
            "pairwise_agreement_non_forced": pair_agreements(open_menus, roles),
            "by_history": {
                lineup: {
                    "non_forced": len(subset),
                    "pairwise_agreement_non_forced": pair_agreements(subset, roles),
                }
                for lineup in sorted({row["lineup"] for row in rows})
                if (
                    subset := [
                        menu
                        for row in rows
                        if row["lineup"] == lineup
                        for menu in row["setup"]
                        if menu["prompt"] == prompt and len(menu.get("legal_targets", ())) > 1
                    ]
                )
            },
        }
        if prompt == "BUILD_INITIAL_SETTLEMENT":
            result[prompt]["port_picks"] = {
                role: sum(m["choices"][role] in m["ports"] for m in menus) for role in roles
            }
    return result


def diversity_qualified(summary, minimum_disagreement):
    for prompt, threshold in minimum_disagreement.items():
        row = summary[prompt]
        agreements = row["pairwise_agreement_non_forced"]
        for a, b in combinations(sorted(PROFILES), 2):
            if 1 - agreements[f"{a}/{b}"] / row["non_forced"] < threshold:
                return False
    return True


def pair_agreements(menus, roles):
    return {
        f"{a}/{b}": sum(menu["choices"][a] == menu["choices"][b] for menu in menus)
        for a, b in combinations(roles, 2)
    }


def game_summary(rows, boards):
    controls = {
        (r["board"], r["seat"]): r for r in rows if r["lineup"] == "mixed" and r["arm"] == "raw"
    }
    summary = {}
    for lineup, arm in sorted({(r["lineup"], r["arm"]) for r in rows}):
        table = [r for r in rows if (r["lineup"], r["arm"]) == (lineup, arm)]
        wins_by_board = Counter()
        delta_by_board = Counter()
        role_wins = Counter()
        role_games = Counter()
        for row in table:
            board, seat = row["board"], row["seat"]
            control = controls[board, seat]
            common = min(len(control["rolls"]), len(row["rolls"]))
            if row["rolls"][:common] != control["rolls"][:common]:
                raise ValueError(f"Chance tape diverged on {board}/{seat}")
            wins_by_board[board] += row["won"]
            delta_by_board[board] += row["won"] - control["won"]
            for offset, role in enumerate(row["roles"], 1):
                role_games[role] += 1
                role_wins[role] += row["winner"] == (seat + offset) % 4
        summary[f"{lineup}/{arm}"] = {
            "games": len(table),
            "focal_wins": sum(wins_by_board.values()),
            "focal_win_interval": _interval([wins_by_board[b] for b in boards]),
            "paired_net_wins": sum(delta_by_board.values()),
            "paired_interval": _interval([delta_by_board[b] for b in boards]),
            "board_deltas": [delta_by_board[b] for b in boards],
            "opponent_wins": dict(role_wins),
            "opponent_games": dict(role_games),
        }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--phase", choices=("smoke", "audit", "panel"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    protocol = json.loads(args.protocol.read_text())
    files = sorted(set(Path("src/colonist_rl").rglob("*.py")) | set(Path("tools").glob("*.py")))
    source = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    fingerprint = hashlib.sha256(
        json.dumps([protocol, source], sort_keys=True).encode()
    ).hexdigest()
    try:
        native = verify_native_installation()
    except RuntimeError as error:
        native = {"unavailable": str(error)}
    args.out.mkdir(parents=True, exist_ok=True)
    directory = args.out / "cases"
    directory.mkdir(exist_ok=True)
    boards = protocol[args.phase]
    variants = [(lineup, "raw") for lineup in ("mixed", *protocol["lineups"])]
    if args.phase != "audit":
        variants += [("mixed", profile) for profile in PROFILES]
    jobs = [
        (args.phase, b, s, lineup, arm, protocol, directory, fingerprint)
        for b in boards
        for s in protocol["seats"]
        for lineup, arm in variants
    ]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(run_case, jobs))
    summary = {
        "phase": args.phase,
        "source_head": protocol["engine_base"],
        "fingerprint": fingerprint,
        "backend": rows[0]["backend"],
        "native": native,
        "summary": audit_summary(rows) if args.phase == "audit" else game_summary(rows, boards),
    }
    if args.phase == "audit":
        summary["diversity_qualified"] = diversity_qualified(
            summary["summary"], protocol["minimum_disagreement"]
        )
    (args.out / "source.json").write_text(json.dumps(source, indent=2, sort_keys=True) + "\n")
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
