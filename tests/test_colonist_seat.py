import json
import os
import subprocess
import sys
from collections import Counter
from dataclasses import asdict, replace
from io import StringIO
from itertools import count
from pathlib import Path
from queue import Queue
from threading import Thread
from types import SimpleNamespace

import pytest

from catan_bot.adapters.colonist.__main__ import main as adapter_main
from catan_bot.adapters.colonist.seat import FORMAT, BotSeat
from catan_bot.adapters.errors import PerceptionError
from catan_bot.adapters.observation_io import observation_to_dict
from catan_bot.contracts import Action
from catan_bot.dynamic_market import Market
from catan_bot.dynamic_play import dynamic_v9_player
from catan_bot.opponents import HeuristicPolicy
from catan_bot.simulator import FourPlayerGame


def request(view, decision_id, op="move", **fields):
    return {
        "format": FORMAT,
        "version": 1,
        "decision_id": decision_id,
        "observation": observation_to_dict(view),
        "op": op,
        **fields,
    }


def test_stdio_smoke_reuses_result_for_retries():
    view = FourPlayerGame().reset(17)
    opening = request(view, 8)
    changed = request(view, 8, op="quote", history={"remaining": 0})
    requests = "\n".join(map(json.dumps, (opening, opening, changed)))
    result = subprocess.run(
        [sys.executable, "-m", "catan_bot.adapters.colonist.seat", "--seat", str(view.player_id)],
        input=requests + "\n",
        check=False,
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 2
    first, retry = map(json.loads, result.stdout.splitlines())
    assert first == retry
    assert first["observation_version"] == view.context.version
    assert view.legal_actions[first["action_index"]].kind == "BUILD_SETTLEMENT"
    assert "decision_id was reused" in result.stderr


def test_seat_rejects_other_players_and_old_positions():
    game = FourPlayerGame()
    view = game.reset(17)
    bot = BotSeat(view.player_id, dynamic_v9_player())
    with pytest.raises(PerceptionError, match="belong to this bot seat"):
        bot.handle(request(replace(view, player_id=(view.player_id + 1) % 4), 0))
    newer = replace(view, context=replace(view.context, version=view.context.version + 1))
    bot.handle(request(newer, 1))
    with pytest.raises(PerceptionError, match="obsolete position"):
        bot.handle(request(view, 2))


@pytest.mark.parametrize("seed", (3, 11, 17, 29, 43, 59, 71, 101))
def test_four_seats_roundtrip_every_move_through_a_complete_game(seed, tmp_path, capsys):
    game = FourPlayerGame(max_steps=900)
    view = game.reset(seed)
    workers = [BotSeat(seat, HeuristicPolicy(seed + seat)) for seat in range(4)]
    counts = Counter()
    actions = []
    for decision in range(game.max_steps):
        actor = view.context.actor
        msg = json.loads(json.dumps(request(view, decision)))
        result = workers[actor].handle(msg)
        assert result == workers[actor].handle(msg)
        assert result["seat"] == actor
        assert result["observation_version"] == view.context.version
        action = view.legal_actions[result["action_index"]]
        counts[action.kind] += 1
        view = game.step(action).observation
        after = game.observe(actor)
        actions.append(
            {
                "decision": decision + 1,
                "seat": actor,
                "action_index": result["action_index"],
                "action": asdict(action),
                "observation": msg["observation"],
                "resolution": "committed",
                "after_version": view.context.version,
                "status": f"Winner: seat {game.winner}" if game.winner is not None else "Playing",
                "events": [
                    asdict(event) for event in after.events if event.sequence == game.version
                ],
            }
        )
        assert view.context.version == decision + 1
        game.assert_resource_conservation()
        if game.winner is not None:
            break
    assert game.winner in range(4)
    assert counts["BUILD_SETTLEMENT"] >= 8
    assert counts["BUILD_ROAD"] >= 8
    assert counts["ROLL"] and counts["END_TURN"]
    replay = {
        "format": "catan-bot.referee-actions",
        "version": 1,
        "seed": seed,
        "outcome": actions[-1]["status"],
        "actions": actions,
    }
    directory = Path(os.environ.get("CATAN_BOT_REFEREE_REPLAYS", tmp_path))
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"referee-{seed}.json"
    path.write_text(json.dumps(replay, separators=(",", ":")) + "\n", encoding="utf-8")
    assert adapter_main(["replay", str(path), "--policy", "v8"]) == 0
    (review,) = json.loads(capsys.readouterr().out)["replays"]
    assert len(review["choices"]) == len(actions)


def test_adapter_accepts_a_move_only_model_factory(tmp_path, monkeypatch, capsys):
    (tmp_path / "custom_colonist_model.py").write_text(
        "class Model:\n"
        "    def __init__(self, seat):\n"
        "        self.seat = seat\n"
        "    def act(self, view):\n"
        "        assert view.player_id == self.seat\n"
        "        return view.legal_actions[-1]\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    view = FourPlayerGame().reset(17)
    requests = (request(view, 0), request(view, 1, op="quote", history={"remaining": 1}))
    monkeypatch.setattr(sys, "stdin", StringIO("\n".join(map(json.dumps, requests))))

    assert (
        adapter_main(
            [
                "seat",
                "--seat",
                str(view.player_id),
                "--model-factory",
                "custom_colonist_model:Model",
            ]
        )
        == 0
    )
    move, quote = map(json.loads, capsys.readouterr().out.splitlines())
    assert move["action_index"] == len(view.legal_actions) - 1
    assert quote["proposal"] is None


@pytest.mark.parametrize("bank", [None, (3, 0, 1, 5, 2)])
def test_year_of_plenty_uses_confirmable_pairs_and_preserves_menu_indices(bank):
    view = FourPlayerGame().reset(17)
    single = Action("PLAY_YEAR_OF_PLENTY", resource="SHEEP")
    pair = Action("PLAY_YEAR_OF_PLENTY", resource="SHEEP", second_resource="ORE")
    duplicate = Action("PLAY_YEAR_OF_PLENTY", resource="SHEEP", second_resource="SHEEP")
    unavailable = Action("PLAY_YEAR_OF_PLENTY", resource="BRICK", second_resource="WOOD")
    original = (single, Action("ROLL"), pair)
    if bank is not None:
        original += (duplicate, unavailable)
    view = replace(
        view,
        context=replace(view.context, kind="PLAY_TURN"),
        bank=bank,
        legal_actions=original,
    )

    def choose(observation):
        assert observation.legal_actions == (Action("ROLL"), pair)
        return pair

    worker = BotSeat(view.player_id, SimpleNamespace(act=choose))
    assert worker.handle(request(view, 0))["action_index"] == original.index(pair)


@pytest.fixture
def worker_connection():
    command = [sys.executable, "-m", "catan_bot.adapters.colonist.seat", "--seat", "0"]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as p:
        replies = Queue()

        def collect_replies():
            for line in p.stdout:
                replies.put(line)
            replies.put(None)

        def exchange(message):
            p.stdin.write(json.dumps(message) + "\n")
            p.stdin.flush()
            reply = replies.get(timeout=15)
            assert reply is not None, "worker exited without a decision"
            return json.loads(reply)

        reader = Thread(target=collect_replies, daemon=True)
        reader.start()
        try:
            yield exchange
        finally:
            try:
                p.stdin.close()
                assert p.wait(timeout=15) == 0
            finally:
                if p.poll() is None:
                    p.kill()
                reader.join(timeout=5)


def test_referee_routes_bot_seat_from_opening_to_winner(worker_connection):
    game = FourPlayerGame(max_steps=1100)
    game.reset(17)
    market = Market(game)
    bot_seat = 0
    ids = count()
    opponents = {seat: HeuristicPolicy(seat + 7) for seat in (1, 2, 3)}
    exercised = Counter()

    def call(view, op="move", **fields):
        message = request(view, next(ids), op, **fields)
        reply = worker_connection(message)
        assert reply["decision_id"] == message["decision_id"]
        assert reply["observation_version"] == game.version
        assert reply["seat"] == bot_seat
        exercised[op] += 1
        return reply

    while game.winner is None and game.version < game.max_steps:
        view = game.observe()
        if view.player_id != bot_seat:
            if (
                exercised["trade_reply"] == 0
                and view.context.kind == "PLAY_TURN"
                and view.context.has_rolled
                and any(view.hand)
            ):
                card = next(i for i, amount in enumerate(view.hand) if amount)
                give = [int(i == card) for i in range(5)]
                receive = [int(i == (card + 1) % 5) for i in range(5)]
                quote = market.post(view.player_id, game.version, [bot_seat], give, receive)
                reply_view = market.response_view(quote, bot_seat)
                reply = reply_view.legal_actions[call(reply_view)["action_index"]]
                market.respond(quote, bot_seat, reply)
                if market.active is quote:
                    market.select(quote, view.player_id, bot_seat)
                exercised["trade_reply"] += 1
                continue
            game.step(opponents[view.player_id].act(view))
            continue
        if view.context.kind == "PLAY_TURN" and view.context.has_rolled:
            history = market.history_for(view)
            offer = call(
                view,
                "quote",
                history={
                    "remaining": history.remaining,
                    "declined": sorted(history.declined),
                    "attempted": sorted(history.attempted),
                    "settled": [asdict(trade) for trade in history.settled],
                },
            )["proposal"]
            if offer is not None:
                quote = market.post(view.player_id, game.version, **offer)
                for seat in quote.audience:
                    reply_view = market.response_view(quote, seat)
                    market.respond(quote, seat, opponents[seat].act(reply_view))
                if market.active is quote:
                    partner = call(
                        view, "finalize", quote=asdict(quote), willing=market.willing(quote)
                    )["partner"]
                    if partner is None:
                        market.withdraw(quote, view.player_id)
                    else:
                        market.select(quote, view.player_id, partner)
                continue
        action = view.legal_actions[call(view)["action_index"]]
        exercised[action.kind] += 1
        game.step(action)

    assert game.winner is not None
    assert exercised["BUILD_SETTLEMENT"] >= 2
    assert exercised["ROLL"] > 0
    assert exercised["END_TURN"] > 0
    assert exercised["trade_reply"] == 1
    assert exercised["quote"] > 0
    assert exercised["finalize"] > 0
    assert any(event.kind == "settled" for event in market.history)
    game.assert_resource_conservation()
