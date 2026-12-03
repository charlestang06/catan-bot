"""Two historical, one-action forks at connected harbors whose recipe was one card short."""

import gzip
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict

import collect
import forecast

from colonist_rl.planner.destination_followthrough import _preserves_road_award
from colonist_rl.settlement_sites import connectable_road_edges, connected_settlement_sites


def play(job):
    archived, treatment = job
    root = archived["first"]
    driver, actor, tape, seat, _ = collect.confirmation.setup_confirmation(archived["board"])
    trace = hashlib.sha256()
    decisions = []
    first = None
    settled = None
    actions = []
    for _ in range(5000):
        pending = None
        before = driver.view.context.version
        driver.maybe_offer(focal_policy=actor)
        view = driver.view
        ctx = view.context
        if ctx.version != before:
            trace.update(collect.run.dump(["offer", asdict(ctx.offer)]))
        focal = seat == view.player_id
        action = actor.act(view) if focal else driver.opponent_action()
        if ctx.version == root["version"]:
            assert (
                trace.hexdigest() == root["prefix"]
                and collect.run.digest(collect.observation_to_dict(view)) == root["observation"]
            )
        if (
            focal
            and ctx.version > root["version"]
            and ctx.turn_owner == seat
            and ctx.has_rolled
            and not ctx.free_roads
            and settled is None
        ):
            delay = (ctx.turn_number - root["turn"]) // 4
            if (
                action.kind == "BUILD_ROAD"
                and not first
                and actor.destination_plan.target == root["site"]
                and root["site"]
                in connected_settlement_sites(view.board, view.buildings, view.roads, seat)
            ):
                missing = [
                    max(0, c - h)
                    for c, h in zip(collect.projects.SETTLEMENT_COST, view.hand, strict=True)
                ]
                if sum(missing) == 1:
                    own = next(p for p in view.players if p.player_id == seat)
                    protection = []
                    if actor._finisher.certified_action is action:
                        protection.append("win")
                    if actor._economy.committed_action is action:
                        protection.append("funded")
                    if _preserves_road_award(view, own, action.target):
                        protection.append("award")
                    if any(
                        p.roads_left
                        and action.target
                        in connectable_road_edges(
                            view.board, view.buildings, view.roads, p.player_id
                        )
                        for p in view.players
                        if p.player_id != seat
                    ):
                        protection.append("rival_edge")
                    item = {
                        "version": ctx.version,
                        "own_turn": delay,
                        "hand": list(view.hand),
                        "edge": action.target,
                        "missing": [int(v) for v in missing],
                        "protections": protection,
                        "held_longest_before": own.has_longest_road,
                        "length_before": own.longest_road,
                        "rival_length_before": max(
                            p.longest_road for p in view.players if p.player_id != seat
                        ),
                        "observation": collect.run.digest(collect.observation_to_dict(view)),
                    }
                    decisions.append(item)
                    pending = item
                    if not protection:
                        first = item
                        if treatment:
                            action = next(a for a in view.legal_actions if a.kind == "END_TURN")
            if action.kind in {
                "BUILD_SETTLEMENT",
                "BUILD_ROAD",
                "BUILD_CITY",
                "BUY_DEVELOPMENT_CARD",
            }:
                actions.append([delay, action.kind, action.target])
            if action.kind == "BUILD_SETTLEMENT" and action.target == root["site"]:
                settled = delay
        trace.update(
            collect.run.dump(
                [ctx.version, ctx.turn_number, view.player_id, collect.run.compact(action)]
            )
        )
        result = tape.step(driver, view, collect._action(view, action))
        if pending is not None:
            after = next(p for p in driver.view.players if p.player_id == seat)
            pending["held_longest_after"] = after.has_longest_road
            pending["length_after"] = after.longest_road
        if result.terminated or result.truncated:
            break
    assert result.terminated and not result.truncated
    scores = list(driver.env._actual_vp())
    if not treatment or first is None:
        assert (
            scores == archived["scores"]
            and trace.hexdigest() == archived["trace"]
            and result.winner == archived["winner"]
        )
    return {
        "board": archived["board"],
        "seat": seat,
        "site": root["site"],
        "treated": treatment,
        "candidate_windows": decisions,
        "decision": first,
        "acquired_after_own_turns": settled,
        "winner": result.winner,
        "scores": scores,
        "subsequent_purchases": actions,
        "trace": trace.hexdigest(),
    }


def main():
    with gzip.open(collect.confirmation.JOURNAL, "rt") as stream:
        controls = [
            r["v7"] for line in stream if (r := json.loads(line))["board"] in (927592104, 927592120)
        ]
    jobs = [(c, condition) for c in controls for condition in (False, True)]
    with (
        collect._single_thread_environment(),
        ProcessPoolExecutor(max_workers=2, initializer=collect._configure_worker) as pool,
    ):
        result = list(pool.map(play, jobs))
    assert (
        result[0]["decision"] == result[1]["decision"]
        and result[2]["decision"] == result[3]["decision"]
    )
    forecast.write("harbor-forks.json", result)


if __name__ == "__main__":
    main()
