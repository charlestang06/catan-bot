"""Compare two legal, competing purchases from the same natural v8 game state."""

import argparse
import gzip
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict, view_from_dict
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import Action
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner import PlannerPolicy
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape, new_match

HERE = Path(__file__).resolve().parent
DOMAIN = 997431
SETTLE = "BUILD_SETTLEMENT"
CARD = "BUY_DEVELOPMENT_CARD"


def packed(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def choices(view, stock, previous_target):
    ctx = view.context
    if (
        ctx.kind != "PLAY_TURN" or not ctx.has_rolled or ctx.free_roads or ctx.offer is not None
        or ctx.turn_owner != view.player_id or not 2 <= view.own_victory_points <= 6
        or any(p.victory_points > 8 for p in view.players if p.player_id != view.player_id)
        or stock.kind not in (SETTLE, CARD)
    ):
        return None
    if all(
        held >= settle + card for held, settle, card in
        zip(view.hand, PUBLIC_BUILD_COSTS[SETTLE], PUBLIC_BUILD_COSTS[CARD], strict=True)
    ):
        return None
    site = stock.target if stock.kind == SETTLE else previous_target
    settle = next((a for a in view.legal_actions if a.kind == SETTLE and a.target == site), None)
    card = next((a for a in view.legal_actions if a.kind == CARD), None)
    if settle is not None and card is not None:
        return settle, card
    return None


def continuation(driver, actor, seed, first, other):
    driver, actor = deepcopy((driver, actor))
    tape = ChanceTape(seed, driver, reuse_observations=True)
    deck = hashlib.sha256(packed(driver.env.game.state.development_listdeck)).hexdigest()
    turn = driver.view.context.turn_number
    bought_other = False
    for step in range(5000):
        if step:
            driver.maybe_offer(focal_policy=actor)
        view = driver.view
        if step == 0:
            action = next(a for a in view.legal_actions if a == first)
        elif view.player_id == driver.learner:
            action = actor.act(view)
            if view.context.turn_number == turn and action == other:
                bought_other = True
        else:
            action = driver.opponent_action()
        assert any(action is a for a in view.legal_actions)
        result = tape.step(driver, view, action)
        if result.terminated or result.truncated:
            scores = [driver.env.observe(i).own_victory_points for i in range(4)]
            assert result.terminated and not result.truncated and result.winner in range(4)
            assert scores == list(driver.env._actual_vp()) and scores[result.winner] >= 10
            return {"winner": result.winner, "points": scores, "bought_other": bought_other,
                    "deck": deck, "rolls": tape.rolls}
    raise RuntimeError("Unresolved continuation")


def play(index):
    board = DOMAIN * 1000 + index
    seat = index % 4
    driver = new_match(board, seat, "heuristics")
    driver.policies = {i: PlannerPolicy() for i in range(4) if i != seat}
    actor = PlannerPolicy()
    assert actor.identity == "public-planner-v8" and actor.trade_identity.endswith("road-dev-v1")
    assert driver.planner_trade_timing == "single"
    tape = ChanceTape(_key(DOMAIN, board, seat), driver, reuse_observations=True)
    for _ in range(5000):
        driver.maybe_offer(focal_policy=actor)
        view = driver.view
        if view.player_id == seat:
            previous = actor.destination_plan.target
            action = actor.act(view)
            purchase = choices(view, action, previous)
            if purchase:
                settle, card = purchase
                futures = []
                for f in range(4):
                    seed = _key(DOMAIN, board, seat, f, 1)
                    a = continuation(driver, actor, seed, settle, card)
                    b = continuation(driver, actor, seed, card, settle)
                    assert a["deck"] == b["deck"]
                    assert all(x == y for x, y in zip(a["rolls"], b["rolls"]))
                    futures.append({"seed": seed, "settlement": a, "card": b})
                return {"board": board, "seat": seat, "prior_target": previous,
                        "stock": asdict(action), "settlement_vertex": settle.target,
                        "observation": observation_to_dict(view), "futures": futures}
        else:
            action = driver.opponent_action()
        assert any(action is a for a in view.legal_actions)
        result = tape.step(driver, view, action)
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated
            return {"board": board, "seat": seat, "futures": []}
    raise RuntimeError("Unresolved parent game")


def summarize(rows):
    assert [r["board"] for r in rows] == list(range(997431000, 997431048))
    enrolled = [r for r in rows if r["futures"]]
    totals = {"settlement": 0, "card": 0}
    others = dict.fromkeys(totals, 0)
    gains = losses = 0
    differences = []
    for row in enrolled:
        board_diffs = []
        assert len(row["futures"]) == 4
        view = view_from_dict(row["observation"])
        stock = Action(**row["stock"])
        assert stock in view.legal_actions
        settle, _ = choices(view, stock, row["prior_target"])
        assert view.player_id == row["seat"] and settle.target == row["settlement_vertex"]
        for index, f in enumerate(row["futures"]):
            assert f["seed"] == _key(DOMAIN, row["board"], row["seat"], index, 1)
            a, b = f["settlement"], f["card"]
            assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
            won = {arm: int(f[arm]["winner"] == row["seat"]) for arm in totals}
            for arm in totals:
                winner = f[arm]["winner"]
                assert winner in range(4) and f[arm]["points"][winner] >= 10
                totals[arm] += won[arm]
                others[arm] += f[arm]["bought_other"]
            d = won["settlement"] - won["card"]
            board_diffs.append(d)
            gains += d == 1
            losses += d == -1
        differences.append(np.mean(board_diffs))
    result = {"screened_boards": len(rows), "eligible_boards": len(enrolled),
              "previously_named": sum(r["prior_target"] == r["settlement_vertex"] for r in enrolled),
              "stock_settlement": sum(r["stock"]["kind"] == SETTLE for r in enrolled),
              "futures_per_arm": 4 * len(enrolled), "wins": totals,
              "settlement_only_wins": gains, "card_only_wins": losses,
              "bought_other_same_turn": others}
    if differences:
        draws = np.random.default_rng(99743171).choice(
            differences, size=(20000, len(enrolled)), replace=True
        ).mean(axis=1)
        result["delta_pp"] = 100 * np.mean(differences)
        result["board_ci95_pp"] = (100 * np.quantile(draws, [.025, .975])).tolist()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("run", "score"))
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    journal = HERE / "boards.jsonl.gz"
    if args.phase == "run":
        with _single_thread_environment(), ProcessPoolExecutor(
            max_workers=args.workers, initializer=_configure_worker
        ) as pool:
            rows = list(pool.map(play, range(48)))
        raw = b"".join(packed(r) + b"\n" for r in rows)
        journal.write_bytes(gzip.compress(raw, mtime=0))
    raw = gzip.decompress(journal.read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    summary = summarize(rows)
    summary.update(engine=verify_engine_installation(), journal_sha256=hashlib.sha256(raw).hexdigest())
    path = HERE / "summary.json"
    if args.phase == "run":
        path.write_text(json.dumps(summary, indent=2) + "\n")
    else:
        assert summary == json.loads(path.read_text())
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
