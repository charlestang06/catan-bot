"""Compare Longest Road defense on exact held-award roots and in matched games."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import Action
from colonist_rl.public_turn_planner import _context_supported, _initial_projection
from colonist_rl.race_action_effects import _key
from colonist_rl.road_award_defense import (
    DEFENSE_MODES,
    RoadDefensePolicy,
    assess_defense,
    minimum_defense,
)
from tools.joint_strategy_match import ChanceTape, _opponent, finish_game, new_match, play_setup
from tools.midgame_pivot_study import _board_interval
from tools.race_teacher_study import _bytes, _sha, _source, _write
from tools.turn_win_study import _action

BOARDS = tuple(range(169200000, 169200012))


def _seats(index):
    return (index // 2 % 4, (index // 2 + 1) % 4)


_TAGS = frozenset(("tie", "credible", "winning_takeover", "cut", "unthreatened_buffer"))


def _held(view):
    return next(p.has_longest_road for p in view.players if p.player_id == view.player_id)


def _net_cards(action, view):
    if action.kind == "MARITIME_TRADE":
        return sum(action.give) - sum(action.receive)
    if action.kind == "BUILD_ROAD" and view.context.free_roads == 0:
        return 2
    return {"BUILD_SETTLEMENT": 4, "BUILD_CITY": 5, "BUY_DEVELOPMENT_CARD": 3}.get(action.kind, 0)


def _horizon(driver, root, mode, seed):
    branch = deepcopy(driver)
    if branch.view != root:
        raise ValueError("branch did not preserve the full public view")
    actor = RoadDefensePolicy(mode)
    tape = ChanceTape(seed, branch)
    initial_turn = root.context.turn_number
    own_actions = []
    spent = 0
    result = None
    while True:
        view = branch.view
        if view.context.turn_number >= initial_turn + len(view.players):
            break
        if view.player_id == branch.learner:
            action = _action(view, actor.act(view))
            if view.context.turn_owner == branch.learner:
                own_actions.append(asdict(action))
                spent += _net_cards(action, view)
        else:
            action = _opponent(branch, view)
        result = tape.step(branch, view, action)
        if result.truncated:
            raise ValueError("one-round branch truncated")
        if result.terminated:
            break
    final = branch.env.observe(branch.learner)
    return {
        "terminal": bool(result and result.terminated),
        "winner": result.winner if result else None,
        "focal_vp": final.own_victory_points,
        "holder": next((p.player_id for p in final.players if p.has_longest_road), None),
        "own_actions": own_actions,
        "spent": spent,
        "rolls": tape.rolls,
    }


def _witness_geometry(driver, threat):
    env = driver.env
    state = env.game.state
    board = state.board.copy()
    color = state.colors[threat.rival]
    for edge in threat.roads:
        board.build_road(color, env._id_to_edge[edge])
    if threat.cut is not None:
        board.build_settlement(color, env._vertex_to_node[threat.cut])
    holder = None if board.road_color is None else state.color_to_index[board.road_color]
    if (holder, board.road_lengths[color]) != (threat.holder_after, threat.length):
        raise ValueError("public rival geometry disagreed with independent corrected board")
    return {"holder": holder, "rival_length": board.road_lengths[color]}


def _live_witness(driver, threat, seed):
    """Try the modeled threat at its next own turn using only actual menu actions."""
    branch = deepcopy(driver)
    tape = ChanceTape(seed, branch)
    root = branch.view
    turn = root.context.turn_number + (threat.rival - root.player_id) % len(root.players)
    while True:
        view = branch.view
        standard = _context_supported(view) and any(
            a.kind == "END_TURN" for a in view.legal_actions
        )
        if view.context.turn_number == turn and standard and view.player_id == threat.rival:
            break
        if view.context.turn_number > turn:
            raise ValueError("witness passed its modeled rival turn")
        action = next((a for a in view.legal_actions if a.kind in ("ROLL", "END_TURN")), None)
        if action is None:
            action = (
                RoadDefensePolicy("ordinary").act(view)
                if view.player_id == branch.learner
                else _opponent(branch, view)
            )
        result = tape.step(branch, view, _action(view, action))
        if result.terminated or result.truncated:
            return {"status": "game_ended_before_route", "steps": [], "rolls": tape.rolls}
    intended = [Action("BUILD_ROAD", edge) for edge in threat.roads]
    if threat.cut is not None:
        intended.append(Action("BUILD_SETTLEMENT", threat.cut))
    steps = []
    result = None
    cost = tuple(sum(PUBLIC_BUILD_COSTS[a.kind][i] for a in intended) for i in range(5))
    view = branch.view
    if any(h < c for h, c in zip(view.hand, cost, strict=True)):
        trade = next(
            (
                a
                for a in view.legal_actions
                if a.kind == "MARITIME_TRADE"
                and all(
                    h - g + r >= c
                    for h, g, r, c in zip(view.hand, a.give, a.receive, cost, strict=True)
                )
            ),
            None,
        )
        if trade is not None:
            result = tape.step(branch, view, trade)
            steps.append(asdict(trade))
    played = 0
    for step in intended:
        view = branch.view
        action = next((a for a in view.legal_actions if a == step), None)
        if action is None:
            return {"status": "not_affordable_from_menu", "steps": steps, "rolls": tape.rolls}
        result = tape.step(branch, view, action)
        steps.append(asdict(action))
        played += 1
        if result.truncated:
            raise ValueError("live witness truncated")
        if result.terminated:
            break
    holder = next((p.player_id for p in branch.env.observe().players if p.has_longest_road), None)
    if played == len(intended) and holder != threat.holder_after:
        raise ValueError("real played rival route changed the award unexpectedly")
    return {
        "status": "played" if played == len(intended) else "won_before_suffix",
        "steps": steps,
        "holder": holder,
        "winner": result.winner if result else None,
        "rolls": tape.rolls,
    }


def _plan_replay(driver, defense, plan, seed):
    if plan is None:
        return None
    branch = deepcopy(driver)
    tape = ChanceTape(seed, branch)
    for step in plan.steps:
        view = branch.view
        intention = Action(step.kind, step.target, give=step.give, receive=step.receive)
        action = next((a for a in view.legal_actions if a == intention), None)
        if action is None:
            raise ValueError("minimum plan suffix missing from exact live menu")
        result = tape.step(branch, view, action)
        if result.truncated:
            raise ValueError("defense witness truncated")
        if result.terminated:
            return {"steps": len(plan.steps), "direct_win": result.winner == branch.learner}
    remaining = defense.risk(_initial_projection(branch.env.observe(branch.learner)))
    if (plan.neutralizes == "all" and remaining[1] != 0) or remaining[0]:
        raise ValueError("replayed minimum defense left its forecast target open")
    return {"steps": len(plan.steps), "direct_win": False, "risk_after": remaining}


def _representative_threats(view, threats):
    if not threats:
        return ()
    ordered = sorted(
        threats,
        key=lambda t: (-t.game_winning, -t.confidence, len(t.roads), t.rival, t.roads, t.cut or -1),
    )
    candidates = [ordered[0]]
    cuts = [t for t in ordered if t.cut is not None]
    if cuts:
        candidates.append(cuts[0])
    lengths = {p.player_id: p.longest_road for p in view.players}
    bridges = [t for t in ordered if t.roads and t.length - lengths[t.rival] > len(t.roads)]
    if bridges:
        candidates.append(bridges[0])
    return tuple(dict.fromkeys(candidates))


def _audit_root(driver, view, defense, choices, tags, board):
    seed = _key(board, 200, driver.learner, view.context.version)
    plan = minimum_defense(view, defense)
    horizons = {mode: _horizon(driver, view, mode, seed) for mode in DEFENSE_MODES}
    for mode, outcome in horizons.items():
        if outcome["own_actions"][0] != asdict(choices[mode]):
            raise ValueError("audited first action differs from matched replay")
        if any(a != b for a, b in zip(horizons["ordinary"]["rolls"], outcome["rolls"])):
            raise ValueError("audited one-round chance diverged")
    witnesses = [
        {
            "route": asdict(threat),
            "geometry": _witness_geometry(driver, threat),
            "live": _live_witness(driver, threat, seed),
        }
        for threat in _representative_threats(view, defense.threats)
    ]
    original = observation_to_dict(view)
    return {
        "board": board,
        "seat": driver.learner,
        "turn": view.context.turn_number,
        "version": view.context.version,
        "seed": seed,
        "tags": tags,
        "root_sha256": _sha(original),
        "observation": original,
        "choices": {mode: view.legal_actions.index(action) for mode, action in choices.items()},
        "threat_count": len(defense.threats),
        "plan": asdict(plan) if plan else None,
        "plan_replay": _plan_replay(driver, defense, plan, seed),
        "horizons": horizons,
        "witnesses": witnesses,
    }


class _Actor:
    def __init__(self, mode, driver, board, cases, covered):
        self.mode, self.driver, self.board = mode, driver, board
        self.policy = RoadDefensePolicy(mode)
        self.cases, self.covered = cases, covered
        self.counts = Counter()
        self.last_examined = -1

    def _inspect(self, view, ordinary):
        turn = view.context.turn_number
        if (
            turn == self.last_examined
            or self.covered == _TAGS
            or len(view.legal_actions) < 2
            or not _context_supported(view)
        ):
            return
        self.last_examined = turn
        defense = assess_defense(view)
        if defense is None:
            return
        fixed = RoadDefensePolicy("fixed").act(view)
        own = next(p for p in view.players if p.player_id == view.player_id)
        tags = set()
        if any(
            p.player_id != view.player_id and p.longest_road == own.longest_road
            for p in view.players
        ):
            state = self.driver.env.game.state
            if state.color_to_index[state.board.road_color] != view.player_id:
                raise ValueError("corrected board did not preserve the incumbent tie")
            tags.add("tie")
        if defense.threats:
            tags.add("credible")
        if any(t.game_winning for t in defense.threats):
            tags.add("winning_takeover")
        if any(t.cut is not None for t in defense.threats):
            tags.add("cut")
        if (
            not defense.threats
            and fixed != ordinary
            and fixed.kind in ("BUILD_ROAD", "MARITIME_TRADE")
        ):
            tags.add("unthreatened_buffer")
        if tags - self.covered:
            minimum = RoadDefensePolicy("minimum").act(view)
            choices = {"ordinary": ordinary, "fixed": fixed, "minimum": minimum}
            self.cases.append(
                _audit_root(self.driver, view, defense, choices, tuple(sorted(tags)), self.board)
            )
            self.covered.update(tags)

    def act(self, view):
        action = self.policy.act(view)
        holder = _held(view)
        if holder and self.mode == "ordinary":
            self._inspect(view, action)
        if holder and view.context.actor == view.context.turn_owner == view.player_id:
            self.counts["held_decisions"] += 1
            self.counts["held_net_cards"] += _net_cards(action, view)
            if action.kind == "BUILD_ROAD" and view.context.free_roads == 0:
                self.counts["held_paid_roads"] += 1
        if self.policy.last_plan is not None:
            self.counts["defense_actions"] += 1
            self.counts["defense_net_cards"] += _net_cards(action, view)
        return action


def _board(job):
    index, board, out = job
    table = ("heuristics", "mixed")[index % 2]
    rows, cases = [], []
    covered = set()
    for seat in _seats(index):
        setup = new_match(board, seat, table)
        _, journal = play_setup(setup)
        seed = _key(board, 200, seat)
        games = {}
        for mode in DEFENSE_MODES:
            driver = deepcopy(setup)
            actor = _Actor(mode, driver, board, cases, covered)
            games[mode] = finish_game(driver, actor, ChanceTape(seed, driver)) | {
                "held_spend": dict(actor.counts)
            }
        for game in games.values():
            if any(a != b for a, b in zip(game["rolls"], games["ordinary"]["rolls"])):
                raise ValueError("paired full games did not share dice")
        rows.append(
            {
                "board": board,
                "seat": seat,
                "table": table,
                "setup": journal,
                "seed": seed,
                "games": games,
            }
        )
    payload = {"board": board, "table": table, "rows": rows, "cases": cases}
    _write(Path(out) / f"board-{board}.json", payload)
    return payload


def _games_summary(rows):
    by_mode = {mode: [r["games"][mode] for r in rows] for mode in DEFENSE_MODES}
    return {
        "pairs": len(rows),
        "arms": {
            mode: {
                "wins": sum(g["won"] for g in games),
                "mean_vp": sum(g["focal_vp"] for g in games) / len(rows),
                "final_awards": sum(g["final_longest_road"] for g in games),
                "held_paid_roads": sum(g["held_spend"].get("held_paid_roads", 0) for g in games),
                "held_net_cards": sum(g["held_spend"].get("held_net_cards", 0) for g in games),
                "defense_actions": sum(g["held_spend"].get("defense_actions", 0) for g in games),
                "defense_net_cards": sum(
                    g["held_spend"].get("defense_net_cards", 0) for g in games
                ),
                "all_roads": sum(g["focal_actions"].get("BUILD_ROAD", 0) for g in games),
                "settlements": sum(g["focal_actions"].get("BUILD_SETTLEMENT", 0) for g in games),
                "cities": sum(g["focal_actions"].get("BUILD_CITY", 0) for g in games),
            }
            for mode, games in by_mode.items()
        },
        "paired": {
            f"{mode}_vs_{parent}": {
                "gained": sum(
                    a["won"] and not b["won"]
                    for a, b in zip(by_mode[mode], by_mode[parent], strict=True)
                ),
                "lost": sum(
                    b["won"] and not a["won"]
                    for a, b in zip(by_mode[mode], by_mode[parent], strict=True)
                ),
                "interval": _board_interval(
                    [
                        r | {"applied_deltas": [int(a["won"]) - int(b["won"])]}
                        for r, a, b in zip(rows, by_mode[mode], by_mode[parent], strict=True)
                    ],
                ),
            }
            for mode, parent in (
                ("minimum", "fixed"),
                ("minimum", "ordinary"),
                ("fixed", "ordinary"),
            )
        },
    }


def _audit_summary(cases):
    return {
        "roots": len(cases),
        "tags": dict(Counter(tag for c in cases for tag in c["tags"])),
        "exact_defense_replays": sum(c["plan_replay"] is not None for c in cases),
        "witnesses": dict(Counter(w["live"]["status"] for c in cases for w in c["witnesses"])),
        "horizons": {
            mode: {
                "awards_held": sum(c["horizons"][mode]["holder"] == c["seat"] for c in cases),
                "rival_wins": sum(
                    c["horizons"][mode]["winner"] not in (None, c["seat"]) for c in cases
                ),
                "spent": sum(c["horizons"][mode]["spent"] for c in cases),
            }
            for mode in DEFENSE_MODES
        },
    }


def run(out, workers, boards=BOARDS):
    out.mkdir(parents=True, exist_ok=False)
    source = _source()
    source["runner"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    source["common_runner"] = hashlib.sha256(
        Path(__file__).with_name("joint_strategy_match.py").read_bytes()
    ).hexdigest()
    _write(out / "intent.json", {"boards": boards, "source": source, "modes": DEFENSE_MODES})
    start = time.monotonic()
    packets = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for block in pool.map(_board, [(i, b, out) for i, b in enumerate(boards)]):
            packets.append(block)
            print(f"road defense board {block['board']} complete", flush=True)
    rows = [r for p in packets for r in p["rows"]]
    cases = [c for p in packets for c in p["cases"]]
    if {(r["board"], r["seat"]) for r in rows} != {
        (b, s) for index, b in enumerate(boards) for s in _seats(index)
    }:
        raise ValueError("need both scheduled matched seats for each board")
    report = _games_summary(rows) | {
        "by_table": {
            table: _games_summary(group)
            for table in ("heuristics", "mixed")
            if (group := [r for r in rows if r["table"] == table])
        },
        "audit": _audit_summary(cases),
        "elapsed_seconds": time.monotonic() - start,
    }
    _write(out / "summary.json", report)
    (out / "rows.json.gz").write_bytes(gzip.compress(_bytes(packets), mtime=0))
    print(json.dumps(report, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", choices=(1, 2), type=int, default=2)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    run(args.out, args.workers)


if __name__ == "__main__":
    main()
