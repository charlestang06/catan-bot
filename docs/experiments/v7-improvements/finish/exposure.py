"""Give public late-game positions a supply-backed old card and test every positive proof."""

import gzip
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path

from panel import (
    HERE,
    ChanceTape,
    _configure_worker,
    _key,
    _single_thread_environment,
    candidate,
    card,
    digest,
    encoded,
    frozen,
    new_match,
)

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.planner.immediate_turn_win import immediate_win_action


def grant(env, original):
    clone = deepcopy(env)
    state = clone.game.state
    prefix = f"P{original.player_id}_ROAD_BUILDING_"
    p = state.player_state
    source = "held"
    before = p[prefix + "IN_HAND"] + state.development_listdeck.count("ROAD_BUILDING")
    if not p[prefix + "IN_HAND"]:
        if "ROAD_BUILDING" not in state.development_listdeck:
            return None, "empty_supply"
        state.development_listdeck.remove("ROAD_BUILDING")
        p[prefix + "IN_HAND"] += 1
        source = "from_deck"
    p[prefix + "OWNED_AT_START"] = True
    assert p[prefix + "IN_HAND"] + state.development_listdeck.count("ROAD_BUILDING") == before
    clone._observations.clear()
    clone._refresh_actions()
    clone.assert_resource_conservation()
    view = clone.observe()
    assert view.own_victory_points == original.own_victory_points
    assert (view.buildings, view.roads, view.hand) == (
        original.buildings,
        original.roads,
        original.hand,
    )
    if not any(a.kind == "PLAY_ROAD_BUILDING" for a in view.legal_actions):
        return None, "no_legal_card"
    return clone, source


def execute(env, route=None):
    first = env.observe()
    player = candidate.PlannerPolicy()
    moves = []
    for index in range(20):
        view = env.observe()
        assert (
            view.context.turn_number == first.context.turn_number
            and view.player_id == first.player_id
        )
        if route is None:
            if index == 0 and first.context.has_rolled:
                assert player.propose(view) is None
            move = player.act(view)
        else:
            move = next(a for a in view.legal_actions if a == route[index])
        assert any(move is a for a in view.legal_actions)
        moves.append([move.kind, move.target])
        result = env.step(move)
        assert not result.truncated
        if result.terminated:
            assert result.winner == first.player_id and env._actual_vp()[result.winner] >= 10
            assert route is None or len(route) == len(moves)
            return moves
    raise AssertionError("proof failed to finish on this turn")


def board(index):
    seed, seat = 932741000 + index, index % 4
    field = ("hybrid", "peer", "mixed")[index % 3]
    driver = new_match(seed, seat, "heuristics" if field == "peer" else field)
    if field == "peer":
        driver.policies = {p: frozen.PlannerPolicy(funding=False) for p in driver.policies}
    control = frozen.PlannerPolicy()
    tape = ChanceTape(_key(seed, 932741, seat), driver, reuse_observations=True)
    seen, roots = set(), []
    counts = Counter()
    while True:
        driver.maybe_offer(focal_policy=control)
        view = driver.view
        c = view.context
        vp, actor = view.own_victory_points, view.player_id
        key = actor, vp, c.has_rolled
        if (
            c.kind == "PLAY_TURN"
            and c.turn_owner == actor
            and not c.free_roads
            and not c.offer
            and not c.has_played_development_card
            and 7 <= vp <= 9
            and key not in seen
        ):
            seen.add(key)
            clone, source = grant(driver.env, view)
            counts[source] += 1
            if clone is not None:
                altered = clone.observe()
                phase = "post" if c.has_rolled else "pre"
                counts[phase + "_legal"] += 1
                route = card.find_road_building_finish(altered)
                if route:
                    paid = len(route) > 3 or route[-1].kind in ("BUILD_SETTLEMENT", "BUILD_CITY")
                    counts[phase + ("_paid" if paid else "_free")] += 1
                    baseline = frozen.PlannerPolicy()
                    base_move = baseline.act(altered)
                    v7_certified = (
                        immediate_win_action(altered) is base_move
                        or baseline._finisher.certified_action is base_move
                    )
                    executed = execute(deepcopy(clone), route)
                    actual = execute(clone)
                    roots.append(
                        {
                            "actor": actor,
                            "vp": vp,
                            "turn": c.turn_number,
                            "version": c.version,
                            "phase": phase,
                            "source": source,
                            "paid_build": paid,
                            "v7_action": [base_move.kind, base_move.target],
                            "v7_existing_proof": v7_certified,
                            "proof_executed": executed,
                            "v8_executed": actual,
                            "rival_holds_road": any(
                                p.has_longest_road and p.player_id != actor for p in view.players
                            ),
                            "view_sha256": digest(encoded(observation_to_dict(altered))),
                        }
                    )
        action = control.act(view) if actor == seat else driver.opponent_action()
        result = tape.step(driver, view, action)
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated
            return {"board": seed, "field": field, "counts": counts, "roots": roots}


def main():
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(2, initializer=_configure_worker) as pool,
    ):
        rows = list(pool.map(board, range(24)))
    raw = b"".join(encoded(row) + b"\n" for row in rows)
    (HERE / "exposure.jsonl.gz").write_bytes(gzip.compress(raw, mtime=0))
    counts = sum((Counter(r["counts"]) for r in rows), Counter())
    roots = [s for row in rows for s in row["roots"]]
    report = {
        "boards": len(rows),
        "counts": counts,
        "boards_with_proof": sum(bool(r["roots"]) for r in rows),
        "proofs": len(roots),
        "solver_and_policy_native_terminal_wins": [len(roots), len(roots)],
        "v7_v8_different_root": sum(s["v7_action"] != s["v8_executed"][0] for s in roots),
        "v7_existing_proof": sum(s["v7_existing_proof"] for s in roots),
        "v8_used_card": sum(s["v8_executed"][0][0] == "PLAY_ROAD_BUILDING" for s in roots),
        "rival_road_holder_at_root": sum(s["rival_holds_road"] for s in roots),
        "source_sha256": digest(Path(__file__).read_bytes()),
        "protocol_sha256": digest((HERE / "EXPOSURE-PROTOCOL.md").read_bytes()),
        "journal_sha256": digest(raw),
    }
    (HERE / "exposure-summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
