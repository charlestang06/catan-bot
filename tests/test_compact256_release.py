import hashlib
import json
from collections import Counter
from io import StringIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from colonist_rl.adapters import compact256_runtime as runtime
from colonist_rl.adapters.compact256 import CompactPlayer, CompactTable
from colonist_rl.adapters.lanzenbrecher import LanzenTable
from colonist_rl.cli import main
from colonist_rl.contracts import Action
from colonist_rl.dynamic_market import QuoteRequest
from colonist_rl.simulator import corrected_game
from colonist_rl.v9_matches import V9MatchDriver

WOOD = (1, 0, 0, 0, 0)
ORE = (0, 0, 0, 0, 1)
SHEEP = (0, 0, 1, 0, 0)
WOOD_SHEEP = (1, 0, 1, 0, 0)


def test_release_wheel_pins_open_seat_sources_and_launcher():
    metadata = runtime._pinned_manifest(runtime.ASSETS)
    assert metadata["abi"] == "macOS arm64"
    assert metadata["model_bytes"] == 8_167_669
    assert runtime._sha256(runtime.ASSETS / "run.py") == metadata["files"]["run.py"]
    for name, digest in runtime.BRIDGE_SHA256.items():
        assert runtime._sha256(runtime.BRIDGE / name) == digest


def test_bootstrap_assembles_local_files_and_rejects_mutation(tmp_path, monkeypatch, capsys):
    sources, destination = tmp_path / "authorized materials", tmp_path / "verified model"
    assets = tmp_path / "launcher"
    assets.mkdir()
    (assets / "run.py").write_bytes(b"launcher")
    files = {"run.py": assets / "run.py"}
    for name in ("dotnet/dotnet", "worker/OpenSeat.dll", runtime.GRAPH):
        file = sources / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(name)
        files[name] = file
    files["dotnet/dotnet"].chmod(0o755)
    manifest = assets / "manifest.json"
    manifest.write_text(json.dumps({"upstream": "fixture", "files": {
        name: hashlib.sha256(file.read_bytes()).hexdigest() for name, file in files.items()
    }}))
    monkeypatch.setattr(runtime, "ASSETS", assets)
    monkeypatch.setattr(runtime, "MANIFEST_SHA256", runtime._sha256(manifest))
    monkeypatch.setenv(runtime.PACKAGE_VARIABLE, str(destination))

    assert main(["v12", "--assemble", str(sources)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["selector"] == "compact256-native" and output["visits"] == 256
    assert main(["compact256", "--verify"]) == 0
    assert json.loads(capsys.readouterr().out) == output
    assert runtime.assemble(sources, destination) == output
    (destination / "worker/OpenSeat.dll").write_text("changed")
    with pytest.raises(SystemExit, match="2"):
        main(["v12", "--verify"])
    assert "worker/OpenSeat.dll" in capsys.readouterr().err


def test_practice_selects_the_installed_worker_and_rejects_a_damaged_install(tmp_path, monkeypatch):
    from colonist_rl.adapters import compact256_practice as practice

    base = tmp_path / "native"
    installed = practice.installed_package(base)
    monkeypatch.setenv(runtime.PACKAGE_VARIABLE, str(base))
    verify = Mock(wraps=runtime._verified_identity)
    monkeypatch.setattr(runtime, "_verified_identity", verify)
    monkeypatch.setattr(runtime, "worker_command", lambda package: [str(package / "run.py")])

    with pytest.raises(ValueError, match="pinned manifest"):
        practice.practice_command()
    verify.assert_called_once_with(base, runtime.MANIFEST_SHA256)

    installed.mkdir()
    (installed / "manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="pinned manifest"):
        practice.practice_command()
    verify.assert_called_with(installed, practice.PRACTICE_PIN)

    verify.side_effect = lambda package, pin: {"manifest_sha256": pin}
    assert practice.practice_command() == [str(installed / "run.py")]


def test_v12_requires_an_authorized_package(monkeypatch, capsys):
    monkeypatch.delenv(runtime.PACKAGE_VARIABLE, raising=False)
    with pytest.raises(SystemExit, match="2"):
        main(["v12", "--verify"])
    assert runtime.PACKAGE_VARIABLE in capsys.readouterr().err


def test_native_transcript_matches_real_counter_market_and_only_settles_selected_terms():
    env = corrected_game(public_bank_and_discards=True, cache_observations=True)
    view = env.reset(seed=0)
    for _ in range(18):
        move = next(
            (action for action in view.legal_actions if action.kind in ("ROLL", "END_TURN")),
            view.legal_actions[0],
        )
        view = env.step(move).observation
    assert view.player_id == 0 and view.hand == (1, 0, 2, 0, 0)
    table = object.__new__(CompactTable)
    table._quote, table._pending = None, None
    table.state = lambda: {"current": 0, "prompt": "main", "offer": None}
    table.market_counts = {seat: Counter() for seat in (0, 3)}
    wire = []
    table._step = lambda seat, move, **kwargs: wire.append((seat, move))

    def ask(seat, legal, **kwargs):
        if seat == 3:
            assert kwargs["pending"]["answers"] == {"2": "accept"}
            return ["counter", {"give": {"lumber": 1, "wool": 1}, "get": {"ore": 1}}]
        assert (seat, legal) == (0, [["cancel"], ["confirm", {"partner": 2}],
                                    ["confirm", {"partner": 3}]])
        return ["confirm", {"partner": 3}]

    table.ask = ask
    driver = V9MatchDriver(env, 0, 0, compact256=True)
    driver.lanzen = table
    buyer, seller = CompactPlayer(table, 0), CompactPlayer(table, 3)
    driver._open_negotiation(
        view, QuoteRequest((2, 3), SHEEP, ORE), buyer, driver.market.history_for(view),
    )
    assert driver.view.player_id == 2
    driver.step(next(action for action in driver.view.legal_actions if action.kind == "ACCEPT_TRADE"))
    assert driver.view.player_id == 3
    seller_reply = seller.act(driver.view)
    assert (seller_reply.give, seller_reply.receive) == (ORE, WOOD_SHEEP)
    result = driver.step(seller_reply)
    assert result.observation.hand == (0, 0, 1, 0, 1)
    assert driver.negotiation is None
    for seat in range(4):
        event, = [event for event in env.observe(seat).events if event.kind == "COUNTER_POSTED"]
        assert (event.actor, event.recipient, event.give, event.receive) == (3, 0, ORE, WOOD_SHEEP)
    assert wire == [
        (0, ["offer", {"to": [2, 3], "give": {"wool": 1}, "get": {"ore": 1}}]),
        (2, ["respond", {"accept": True}]),
        (3, ["counter", {"give": {"lumber": 1, "wool": 1}, "get": {"ore": 1}}]),
        (0, ["confirm", {"partner": 3}]),
    ]
    assert driver.market_metrics()["focal_counters_taken_as_owner"] == 1
    env.assert_resource_conservation()



@pytest.mark.parametrize("winner", [None, 0])
def test_close_reaps_every_worker_with_a_partial_stats_receipt(winner):
    table = object.__new__(CompactTable)
    table.env = SimpleNamespace(_actual_vp=lambda: (10, 5, 4, 2))
    table.osp = SimpleNamespace(AgentFailure=OSError)
    table.identity = {"selector": "compact256-native", "transport": {"mode": "isolated"}}
    table.market_counts = {seat: Counter() for seat in range(3)}
    agents = [Mock() for _ in range(3)]
    partial = '{"type":"stats","seat":'

    def valid_stats(seat):
        return json.dumps({
            "type": "stats", "seat": seat, "game_id": f"game-{seat}",
            "fair": True, "lost": False, "search": runtime.SEARCH_PROFILE,
            "searches": 1, "iterations": 256,
        }, separators=(",", ":")) + "\n"

    logs = [StringIO(partial), StringIO(valid_stats(1) + partial), StringIO(valid_stats(2))]
    table.peers = {
        seat: (agents[seat], f"game-{seat}", logs[seat], [float(seat)])
        for seat in range(3)
    }

    if winner is None:
        reports = table.close()
        assert set(reports) == {"1", "2"}
        assert reports["1"]["decision_ms"] == [1.0]
        assert reports["2"]["model"] == table.identity
    else:
        with pytest.raises(RuntimeError, match="lacks an intact fair worker receipt"):
            table.close(winner=winner)
    assert not table.peers
    assert all(log.closed for log in logs)
    for seat, agent in enumerate(agents):
        agent.send.assert_called_once_with({
            "type": "after", "game_id": f"game-{seat}", "winner": winner,
            "vp": (10, 5, 4, 2), "truncated": winner is None,
        })
        agent.close.assert_called_once_with(wait=3)


def test_completed_discard_is_public_with_bank_but_partial_bundle_is_private():
    from test_simulator import play_to_preroll

    env = corrected_game(public_bank_and_discards=True)
    view = play_to_preroll(env)
    owner = view.player_id
    state = env.game.state
    state.player_state.update({f"P{owner}_WOOD_IN_HAND": 8})
    # Reconcile existing public starting cards before injecting the fixture's hand.
    previous = view.hand[0]
    change = 8 - previous
    state.resource_freqdeck[0] -= change
    for ledger in env._ledgers:
        ledger.apply_delta(owner, (change, 0, 0, 0, 0))
    env._discard_remaining = {owner: 2}
    state.is_discarding = True
    env._refresh_actions()
    observer = (owner + 1) % 4
    before = env.observe(observer)
    discard = Action("DISCARD_RESOURCE", resource="WOOD")
    env.step(discard)
    middle = env.observe(observer)
    assert middle.bank == before.bank
    assert middle.players[owner].resource_count == before.players[owner].resource_count
    assert not any(event.kind == "DISCARD" for event in middle.events)
    env.step(discard)
    after = env.observe(observer)
    assert after.bank[0] == before.bank[0] + 2
    assert after.players[owner].resource_count == before.players[owner].resource_count - 2
    event, = [event for event in after.events if event.kind == "DISCARD"]
    assert (event.actor, event.resource, event.count) == (owner, "WOOD", 2)


def test_v12_uses_the_qualified_seed_schema_with_unchanged_legacy_export():
    from colonist_rl.adapters.observation_io import observation_to_dict, view_from_dict
    from colonist_rl.planner.public_turn_planner import _json_fields

    legacy = corrected_game().reset(42)
    public = corrected_game(public_bank_and_discards=True).reset(42)
    assert "legal_move_preset" not in _json_fields(legacy)
    assert "legal_move_preset" in _json_fields(public)
    assert _json_fields(public)["legal_move_preset"] is None
    assert "legal_move_preset" not in observation_to_dict(legacy)["observation"]
    assert view_from_dict(observation_to_dict(public)) == public


def test_warm_compact_seats_share_host_across_nested_evaluations(monkeypatch):
    from colonist_rl.adapters import compact256_warm as warm

    monkeypatch.delenv(warm.TRANSPORT_VARIABLE, raising=False)
    transport = warm.transport_identity()
    assert transport == {"mode": "warm", "host_sha256": runtime._sha256(warm.HOST)}
    osp = SimpleNamespace(PROTOCOL="osp", VERSION=2, ANSWER_SECONDS=10)
    host = Mock(next_route=0, closed=False)
    hello = {"type": "handshake", "protocol": "osp", "version": 2,
             "name": runtime.WORKER_NAME, "needs": "truth", "observe": True,
             "rulesets": ["catanatron"]}
    host.exchange.side_effect = [
        {"answer": hello, "stderr": ""}, {"answer": hello, "stderr": ""},
        {"answer": None, "stderr": '{"type":"stats"}\n'}, {},
        {}, {"answer": hello, "stderr": ""}, {},
    ]
    factory = Mock(return_value=host)
    monkeypatch.setattr(warm, "WarmHost", factory)
    log = StringIO()
    with warm.warm_compact256():
        first = warm.open_peer("compact", osp, log, "unused", transport)
        with warm.warm_compact256():
            second = warm.open_peer("compact", osp, StringIO(), "unused", transport)
            first.send({"type": "after", "game_id": "game"})
            first.close()
            second.close()
        other_game = warm.open_peer("compact", osp, StringIO(), "unused", transport)
        other_game.close()
        host.close.assert_not_called()
    factory.assert_called_once_with("compact")
    host.close.assert_called_once_with()
    assert [call.args[0] for call in host.exchange.call_args_list] == [
        "0", "1", "0", "0", "1", "2", "2",
    ]
    assert log.getvalue() == '{"type":"stats"}\n'


def test_isolated_compact_transport_uses_stock_process(monkeypatch):
    from colonist_rl.adapters import compact256_warm as warm

    monkeypatch.setenv(warm.TRANSPORT_VARIABLE, "isolated")
    osp = SimpleNamespace(OpenSeatAgent=Mock())
    log = StringIO()
    transport = warm.transport_identity()
    assert transport == {"mode": "isolated"}
    assert warm.open_peer("compact", osp, log, "stock command", transport) is (
        osp.OpenSeatAgent.return_value
    )
    osp.OpenSeatAgent.assert_called_once_with("stock command", log)


@pytest.mark.parametrize("mode", ["warm", "isolated"])
def test_native_receipt_identifies_the_cpu_measurement_scope(monkeypatch, mode):
    from colonist_rl.adapters.lanzenbrecher import LanzenTable

    table = object.__new__(CompactTable)
    table.peers = {0: (None, "game", None, [])}
    table.identity = {"transport": {"mode": mode}}
    receipt = {"seat": 0, "game_id": "game", "searches": 1, "iterations": runtime.VISITS,
               "search": runtime.SEARCH_PROFILE, "cpu_seconds": 4, "search_seconds": 1}
    monkeypatch.setattr(LanzenTable, "close", lambda *_: {"0": receipt})

    report = table.close()["0"]
    key = "shared_process_cpu_seconds" if mode == "warm" else "cpu_seconds"
    assert {k: v for k, v in report.items() if "cpu_seconds" in k} == {key: 4}
    assert report["search_seconds"] == 1


@pytest.mark.parametrize(
    ("table_type", "move", "accepted"),
    [
        (LanzenTable, ["offer", {}], True),
        (LanzenTable, ["counter", {}], False),
        (CompactTable, ["offer", {}], False),
        (CompactTable, ["counter", {}], True),
    ],
)
def test_open_seat_decision_keeps_generated_action_rules(table_type, move, accepted):
    table = object.__new__(table_type)
    peer = Mock()
    peer.receive.return_value = {"type": "decide", "game_id": "game", "n": 7, "action": move}
    table.peers = {1: (peer, "game", None, [])}
    table.n = 7
    table.state = lambda: {}
    table.osp = SimpleNamespace(state_hash=lambda _: "state-hash")
    legal = [["respond", {"accept": False}]]
    pending = {"from": 0}
    trades = {"counter": {}}

    if accepted:
        assert table.ask(1, legal, pending=pending, trades=trades) == move
    else:
        with pytest.raises(RuntimeError, match="sent an illegal move"):
            table.ask(1, legal, pending=pending, trades=trades)

    peer.send.assert_called_once_with({
        "type": "decide",
        "game_id": "game",
        "n": 7,
        "seat": 1,
        "legal": legal,
        "hash": "state-hash",
        "state": {"current": 1, "prompt": "answer_offer", "offer": pending},
        "trades": trades,
    })
