"""Read-only geometry diagnostics on voluntary road purchases by the released planner."""

import argparse
import gzip
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import Building, Road
from colonist_rl.planner import PlannerPolicy
from colonist_rl.race_action_effects import _key
from colonist_rl.settlement_sites import connected_settlement_sites
from colonist_rl.simulator import corrected_game
from colonist_rl.trades import validate_trade_offer
from tools.fast_paired_study import _configure_worker, _single_thread_environment, _source_digest
from tools.joint_strategy_match import ChanceTape, new_match

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import arena

DOMAIN = 998941
FIELD = ("peers", "mixed")
ROAD = PUBLIC_BUILD_COSTS["BUILD_ROAD"]
SETTLE = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]


def direct(view, buildings, roads, seat):
    return set(connected_settlement_sites(view.board, buildings, roads, seat))


def denial(view, buildings, roads, vertex):
    adjacent = {u for edge in view.board.edges if vertex in edge for u in edge}
    return [
        p.player_id
        for p in view.players
        if p.player_id != view.player_id
        and p.settlements_left
        and direct(view, buildings, roads, p.player_id) & adjacent
    ]


def inspect_road(view, move):
    seat = view.player_id
    actor = next(p for p in view.players if p.player_id == seat)
    edges = sorted(a.target for a in view.legal_actions if a.kind == "BUILD_ROAD")
    assert (
        actor.roads_left >= 1
        and move.target in edges
        and all(h >= cost for h, cost in zip(view.hand, ROAD, strict=True))
    )
    before = direct(view, view.buildings, view.roads, seat)
    combinations = []
    if actor.settlements_left >= 2 and before:
        for edge in edges:
            roads = (*view.roads, Road(edge, seat))
            added = direct(view, view.buildings, roads, seat) - before
            for first in sorted(added):
                assert first in view.board.edges[edge]
                buildings = (*view.buildings, Building(first, seat, 1))
                retained = direct(view, buildings, roads, seat) & before
                for second in sorted(retained):
                    assert first != second and all(
                        set(pair) != {first, second} for pair in view.board.edges
                    )
                    combinations.append(
                        {
                            "edge": edge,
                            "first": first,
                            "second": second,
                            "rivals_first": denial(view, view.buildings, roads, first),
                            "rivals_second_after_first": denial(view, buildings, roads, second),
                        }
                    )
    funded = max(
        n
        for n in (0, 1, 2)
        if all(h >= road + n * site for h, road, site in zip(view.hand, ROAD, SETTLE, strict=True))
    )
    return {
        "turn": view.context.turn_number,
        "version": view.context.version,
        "stock_edge": move.target,
        "hand": view.hand,
        "points": view.own_victory_points,
        "pieces": actor.settlements_left,
        "legal_edges": edges,
        "current_sites": sorted(before),
        "funded_after_road": funded,
        "pairs": combinations,
    }


def play(slot):
    board, seat, chance = (slot[k] for k in ("board", "seat", "chance"))
    driver = new_match(board, seat, "heuristics")
    assert (
        driver.planner_trade_timing == "single"
        and arena.layout(driver.view.board) == slot["layout"]
    )
    focal = PlannerPolicy()
    assert (
        focal.identity == "public-planner-v8"
        and focal.trade_identity == "protected-pricing+conditional-logit-road-dev-v1"
    )
    roles = ["v8"] * 3 if slot["field"] == "peers" else ["v8", "ore_wheat_sheep", "port"]
    shift = (board + seat) % 3
    for offset, role in enumerate(roles[shift:] + roles[:shift], 1):
        driver.policies[(seat + offset) % 4] = (
            PlannerPolicy() if role == "v8" else arena.Specialist(role, chance)
        )
    tape = ChanceTape(chance, driver, reuse_observations=True)
    journal, events = [], []
    for _ in range(5000):
        before = driver.view
        driver.maybe_offer(focal_policy=focal)
        v = driver.view
        if v.context.version != before.context.version:
            offer = v.context.offer
            assert (
                validate_trade_offer(offer, before, before.context)
                and v.player_id == offer.recipient
            )
            events.append(
                [
                    before.context.version,
                    before.context.turn_number,
                    offer.proposer,
                    "offer",
                    asdict(offer),
                ]
            )
        move = focal.act(v) if v.player_id == seat else driver.opponent_action()
        assert any(move is a for a in v.legal_actions)
        events.append([v.context.version, v.context.turn_number, v.player_id, "act", asdict(move)])
        ctx = v.context
        if (
            v.player_id == ctx.turn_owner == seat
            and ctx.kind == "PLAY_TURN"
            and ctx.has_rolled
            and not ctx.free_roads
            and ctx.offer is None
            and len(v.legal_actions) > 1
            and move.kind == "BUILD_ROAD"
        ):
            journal.append(inspect_road(v, move))
        result = tape.step(driver, v, move)
        if result.terminated or result.truncated:
            pts = [driver.env.observe(p).own_victory_points for p in range(4)]
            assert (
                result.terminated and not result.truncated and pts == list(driver.env._actual_vp())
            )
            assert result.winner in range(4) and pts[result.winner] >= 10
            return {
                **slot,
                "winner": result.winner,
                "points": pts,
                "trace": arena.sha(arena.encode(events)),
                "roads": journal,
            }
    raise AssertionError("unresolved game")


def fold(rows):
    output = {}
    for field in ("all", *FIELD):
        selected = [r for r in rows if field in ("all", r["field"])]
        counters = Counter()
        board_counts = Counter()
        example = None
        for r in selected:
            counts = Counter()
            for m in r["roads"]:
                counts["paid"] += 1
                if not m["pairs"]:
                    continue
                counts["available"] += 1
                counts["available_and_can_pay_one_after_road"] += m["funded_after_road"] >= 1
                counts["available_and_can_pay_two_after_road"] += m["funded_after_road"] == 2
                counts["available_before_nine_points"] += m["points"] < 9
                own = [p for p in m["pairs"] if p["edge"] == m["stock_edge"]]
                if own:
                    counts["chosen"] += 1
                else:
                    counts["missed"] += 1
                    counts["missed_and_can_pay_one_after_road"] += m["funded_after_road"] >= 1
                    counts["missed_and_can_pay_two_after_road"] += m["funded_after_road"] == 2
                    counts["missed_and_both_safe_from_direct_rival"] += any(
                        not p["rivals_first"] and not p["rivals_second_after_first"]
                        for p in m["pairs"]
                    )
                    if example is None:
                        example = {**{k: r[k] for k in ("board", "seat", "field")}, **m}
            counters.update(counts)
            board_counts.update(k for k, v in counts.items() if v)
        output[field] = {
            "boards": len(selected),
            "menus": counters,
            "boards_with": board_counts,
            "first_miss": example,
        }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "play", "score", "replay"))
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    freeze_file = HERE / "freeze.json"
    records = HERE / "games.jsonl.gz"
    protocol = arena.sha((HERE / "PROTOCOL.md").read_bytes())
    source = arena.sha(Path(__file__).read_bytes())
    if args.phase == "lock":
        assert not freeze_file.exists()
        env = corrected_game()
        schedule = []
        for i in range(64):
            board = DOMAIN * 1000 + i
            seat = i // 2 % 4
            schedule.append(
                {
                    "board": board,
                    "field": FIELD[i % 2],
                    "seat": seat,
                    "chance": _key(board, DOMAIN, seat),
                    "layout": arena.layout(env.reset(board).board),
                }
            )
        old = arena.previous_layouts()
        for slots in json.loads((HERE.parent / "freeze.json").read_bytes())["stages"].values():
            old.update(s["layout"] for s in slots)
        old.update(arena.layout(env.reset(997431000 + i).board) for i in range(48))
        assert len({s["layout"] for s in schedule} - old) == len(schedule)
        arena.dump(
            freeze_file,
            {
                "protocol": protocol,
                "source": source,
                "game_source": _source_digest(),
                "reused_arena": arena.sha(Path(arena.__file__).read_bytes()),
                "prior_layouts": len(old),
                "schedule": schedule,
            },
        )
        return
    lock = json.loads(freeze_file.read_bytes())
    assert protocol == lock["protocol"] and source == lock["source"]
    if args.phase != "score":
        assert (
            _source_digest() == lock["game_source"]
            and arena.sha(Path(arena.__file__).read_bytes()) == lock["reused_arena"]
        )
    if args.phase == "play":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            data = list(pool.map(play, lock["schedule"]))
        raw = b"".join(arena.encode(r) + b"\n" for r in data)
        records.write_bytes(gzip.compress(raw, mtime=0))
    raw = gzip.decompress(records.read_bytes())
    data = list(map(json.loads, raw.splitlines()))
    for s, r in zip(lock["schedule"], data, strict=True):
        assert all(s[k] == r[k] for k in s) and r["points"][r["winner"]] >= 10
    summary = {
        "freeze_sha256": arena.sha(freeze_file.read_bytes()),
        "journal_sha256": arena.sha(raw),
        "fields": fold(data),
    }
    if args.phase == "play":
        arena.dump(HERE / "summary.json", summary)
    else:
        assert json.loads((HERE / "summary.json").read_bytes()) == summary
    if args.phase == "replay":
        _configure_worker()
        for original in data[:2]:
            independent, _ = arena.run_game(original, "stock")
            assert (
                independent["trace"] == original["trace"]
                and independent["points"] == original["points"]
            )
            assert independent["winner"] == original["winner"] and arena.encode(
                play(original)
            ) == arena.encode(original)
        print("Reproduced two stripped stock traces and all measured geometries.")


if __name__ == "__main__":
    main()
