"""Exercise the screenshot-free renderer boundary with visible browser metadata."""

import json
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from catan_bot.adapters.calibration import ScreenCalibration
from catan_bot.adapters.colonist import attached_frames, solo, staged_execution
from catan_bot.adapters.colonist.attached_board import (
    INSTALL_RENDER_OBSERVER,
    read_attached_confirmation,
    read_attached_position,
)
from catan_bot.adapters.colonist.attached_frames import AttachedFrames
from catan_bot.adapters.colonist.canvas_ledger import CanvasLedger, CanvasPlayer
from catan_bot.adapters.colonist.canvas_opening import _bindings
from catan_bot.adapters.colonist.staged_execution import StagedBrowserAdapter
from catan_bot.adapters.errors import PerceptionPending
from catan_bot.contracts import ZERO, Action

_FIXTURES = Path(__file__).with_name("fixtures")


def _scene(name):
    return json.loads((_FIXTURES / f"colonist-attached-{name}.json").read_text())


def test_attached_scene_round_trips_public_board_and_preview():
    initial = read_attached_position(_scene("board"))
    assert initial.buildings == ((2, "blue", 1), (14, "green", 1))
    assert initial.roads == ((1, "blue"), (23, "green"))
    assert initial.robber_tile == 13
    assert len(initial.board.tiles) == 19
    assert len(initial.board.ports) == 9
    assert {port.resource for port in initial.board.ports} == {
        "WOOD", "BRICK", "SHEEP", "WHEAT", "ORE", None,
    }
    preview = _scene("preview")
    assert read_attached_position(preview) == initial
    target = Action("BUILD_SETTLEMENT", target=30)
    points = {target: initial.vertex_points[30]}
    assert read_attached_confirmation(_scene("board"), points, 66.78) is None
    assert read_attached_confirmation(preview, points, 66.78) == (target, (192.9, 370.5))
    assert read_attached_confirmation(preview, {target: initial.vertex_points[31]}, 66.78) is None


def test_missing_terrain_keeps_attached_play_unverified():
    frame = [item for item in _scene("board") if item["path"] != [0, 1, 1]]
    with pytest.raises(PerceptionPending, match="tiles"):
        read_attached_position(frame)


@pytest.mark.parametrize("action_pause", (None, 1.0))
def test_attached_action_pause_spaces_state_reads_and_starts_after_the_last_action(monkeypatch, action_pause):
    now = 10.0
    ledger = CanvasLedger("Your Turn", "red", (19,) * 5, 25, (CanvasPlayer("red", True, 0, 0, 0, 0, 0),))
    reads = []

    def read_frame():
        reads.append(now)
        return ledger, []

    def wait(seconds):
        nonlocal now
        now += seconds

    transport = SimpleNamespace(
        _check=lambda: "https://colonist.io",
        page=SimpleNamespace(evaluate=lambda script: script == INSTALL_RENDER_OBSERVER),
        read_attached_frame=read_frame,
    )
    monkeypatch.setattr(attached_frames, "monotonic", lambda: now)
    monkeypatch.setattr(attached_frames, "sleep", wait)
    reader = AttachedFrames(transport, 0, normal=True, action_pause=action_pause)
    assert reader.capture_evidence() == b"[]"
    assert reader.capture_evidence() == b"[]"
    now = 11.25
    reader.after_action(SimpleNamespace(action=Action("ROLL"), status="committed"))
    assert reader.capture_evidence() == b"[]"
    if action_pause is None:
        assert 0.075 <= round(reads[1] - reads[0], 3) <= 0.150
        assert 0.075 <= round(reads[2] - 11.25, 3) <= 0.150
    else:
        assert reads == [10.0, 11.0, 12.25]


def test_attached_robber_confirmation_matches_the_raised_destination_marker():
    scene = _scene("robber-preview")
    position = read_attached_position(scene)
    action = Action("MOVE_ROBBER", target=3, partner=3)
    points = {action: position.robber_targets[3]}
    assert read_attached_confirmation(scene, points, 66.78) == (action, (159.5, 260.2))
    assert read_attached_confirmation(scene, {action: position.robber_targets[4]}, 66.78) is None


@pytest.mark.parametrize(("pace", "scenario"), (
    (False, "normal"), (True, "normal"), (False, "shifted"),
    (False, "missed selections"), (True, "deselected"), (False, "unmatched preview"),
    (False, "retry limit"), (False, "unconfirmed placement"), (False, "persistent retries"),
))
def test_attached_watcher_stages_a_settlement_without_screenshot(monkeypatch, pace, scenario):
    initial = _scene("board")
    selected = _scene("preview")
    shifted_scene = [{
        **item,
        "point": [item["point"][0], item["point"][1] - 500],
        "bounds": [item["bounds"][0], item["bounds"][1] - 500, *item["bounds"][2:]],
    } for item in selected]
    placed = initial + [
        {**next(item for item in selected if item["name"] == "settlement_red"), "path": [0, 302]}
    ]
    position = read_attached_position(initial)
    x, y = position.vertex_points[30]
    next(item for item in placed if item["path"] == [0, 302]).update({
        "point": [x - 14.83, y - 19.28],
        "bounds": [x - 14.83, y - 19.28, 29.66, 29.66],
    })
    unmatched_preview = [item for item in selected if item["name"] != "icon_highlight_circle_white"]
    selections = {
        "missed selections": 3,
        "deselected": 2,
        "unmatched preview": 2,
        "persistent retries": 6,
    }.get(scenario, 1)
    now = 0.0

    def wait(seconds):
        nonlocal now
        now += seconds

    monkeypatch.setattr(staged_execution, "time", SimpleNamespace(monotonic=lambda: now))

    class Transport:
        def __init__(self):
            self.clicks = []
            self.trace = []
            self.reads_since_click = 0
            self.page = SimpleNamespace(evaluate=self.evaluate)
            self.input_pause = (lambda: self.trace.append("pause")) if pace else None

        def _check(self):
            return "https://colonist.io"

        def evaluate(self, script):
            assert script == INSTALL_RENDER_OBSERVER
            return True

        def read_attached_frame(self):
            self.trace.append("read")
            self.reads_since_click += 1
            count = len(self.clicks)
            done = count == selections + 1 and scenario not in ("retry limit", "unconfirmed placement")
            players = (
                CanvasPlayer("red", True, int(done), 0, 0, 0, 0),
                CanvasPlayer("blue", False, 1, 0, 0, 0, 1),
                CanvasPlayer("orange", False, 0, 0, 0, 0, 0),
                CanvasPlayer("green", False, 1, 0, 0, 0, 1),
            )
            ledger = CanvasLedger(
                "Place Road" if done else "Place Settlement", "red", (19,) * 5, 25, players, ZERO
            )
            if done:
                return ledger, placed
            if scenario == "shifted" and count == self.reads_since_click == 1:
                return ledger, shifted_scene
            if scenario == "deselected" and count == self.reads_since_click == 1:
                return ledger, selected
            if scenario == "unmatched preview" and count == 1 and self.reads_since_click <= 4:
                assert self.clicks == [points[target]]
                return ledger, unmatched_preview
            if scenario == "retry limit" or count < selections:
                return ledger, initial
            return ledger, selected

        def click(self, x, y):
            if scenario == "unmatched preview" and len(self.clicks) == 1:
                assert self.reads_since_click > 4
            self.trace.append("click")
            self.clicks.append((x, y))
            self.reads_since_click = 0

    transport = Transport()
    reader = AttachedFrames(transport, 0)
    target = Action("BUILD_SETTLEMENT", target=30)
    initial_view = reader.read(reader.capture_evidence()).capture.observation
    points, _ = _bindings(initial_view, reader._position)
    adapter = StagedBrowserAdapter(
        transport=reader,
        reader=reader,
        calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
        authorized=True,
        enabled=True,
        max_captures=24,
        persistent_actions=scenario == "persistent retries",
        poll_interval=1,
        wait=wait,
    )
    outcome = adapter.play_action(SimpleNamespace(act=lambda _: target))
    if scenario == "retry limit":
        assert outcome.status == "ambiguous"
        assert transport.clicks == [points[target]] * 4
    else:
        expected = "ambiguous" if scenario == "unconfirmed placement" else "committed"
        assert outcome.status == expected, outcome.reason
        assert transport.clicks == [points[target]] * selections + [(192.9, 370.5)]
    if pace:
        # Focus can change after the pause, so a planned click may be abandoned.
        assert transport.trace.count("pause") >= len(transport.clicks)
        for index, event in enumerate(transport.trace):
            if event == "click":
                assert transport.trace[index - 2:index] == ["pause", "read"]


def test_solo_inputs_pause_half_a_second_without_starting_a_browser(monkeypatch):
    transport = SimpleNamespace()
    delays = []
    audit_options = []

    @contextmanager
    def match(_):
        yield transport

    def watcher(args, *_, **kwargs):
        assert args.idle_timeout is None
        assert kwargs["persistent_actions"]
        audit_options.append(args.decision_audit)
        for _ in range(5):
            transport.input_pause()
        return 0

    monkeypatch.setattr(solo, "_official_match", match)
    monkeypatch.setattr(solo, "AttachedFrames", lambda *args, **kwargs: SimpleNamespace(
        close=lambda: None, after_action=None, with_policy=None, expire_quote=None,
    ))
    monkeypatch.setattr(solo, "run_watcher", watcher)
    monkeypatch.setattr(solo, "sleep", delays.append)

    def run(*options):
        delays.clear()
        assert solo.main(["--play", "--no-replay", "--attach", "9222", "https://colonist.io/#test", *options]) == 0
        return tuple(delays)

    assert run() == run("--no-decision-audit") == (0.5,) * 5
    assert audit_options == [True, False]


@pytest.mark.parametrize(("repeat", "resume_queue", "queue_pending", "already_queued", "board_pending"), [
    (False, False, False, False, False), (True, False, False, False, False),
    (True, True, False, False, False), (True, True, True, False, False),
    (True, False, False, True, False), (True, False, False, True, True),
])
def test_bridge_waits_in_lobby_and_unpins_verified_finished_match(
    monkeypatch, tmp_path, repeat, resume_queue, queue_pending, already_queued, board_pending,
):
    from catan_bot.adapters.colonist.bridge_worker import (
        ATTACH_RETRY_EXIT, DIRECTORY_ENV, ENDPOINT_ENV, QUEUED_EXIT, REPEAT_ENV, REQUEUE_RETRY_EXIT,
    )

    starts = []
    policy = SimpleNamespace(warm_workers=lambda: starts.append("worker"))

    @contextmanager
    def policy_factory(name, model_factory):
        assert (name, model_factory) == ("v13", None)
        yield lambda _: policy

    def start_browser():
        starts.append("browser")
        return runtime

    url = "https://colonist.io/#next-game"
    finished_url = "https://colonist.io/#previous-game"
    if resume_queue:
        (tmp_path / "completed-match").write_text(url)
    if already_queued:
        (tmp_path / "completed-match").write_text(finished_url)
        (tmp_path / "queued").touch()
    page = SimpleNamespace(
        url=finished_url if already_queued else solo.DEFAULT_URL,
        is_closed=lambda: False,
        locator=lambda _: SimpleNamespace(is_visible=lambda: not board_pending),
        get_by_text=lambda *_args, **_kwargs: SimpleNamespace(is_visible=lambda: page.url == finished_url),
    )
    browser = SimpleNamespace(contexts=[SimpleNamespace(pages=[page])])
    runtime = SimpleNamespace(
        chromium=SimpleNamespace(connect_over_cdp=lambda *_args, **_kwargs: browser),
        stop=lambda: None,
    )
    clock = 0.0

    def sleep(delay):
        nonlocal clock
        clock += delay
        if clock >= 32:
            page.url = url

    def wait_for_url(predicate, *, timeout, wait_until):
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

        assert wait_until == "commit"
        sleep(timeout / 1000)
        if not predicate(page.url):
            raise PlaywrightTimeoutError("still in lobby")

    page.wait_for_url = wait_for_url

    def watcher(*_args, **_kwargs):
        assert not resume_queue
        assert clock >= 32
        assert starts == ["worker", "browser"]
        assert _kwargs["raw_policy"] is policy
        assert (tmp_path / "match").read_text() == url
        assert not (tmp_path / "queued").exists()
        assert not (tmp_path / "completed-match").exists()
        archive = _kwargs["replay_archive"]
        archive.record("game_end", {"winner": 1})
        archive.finish()
        return 0

    monkeypatch.setenv(ENDPOINT_ENV, "ws://127.0.0.1:9222/worker/test")
    monkeypatch.setenv(DIRECTORY_ENV, str(tmp_path))
    monkeypatch.setenv(REPEAT_ENV, str(int(repeat)))
    monkeypatch.setattr(solo, "_start_playwright", start_browser)
    monkeypatch.setattr(solo, "seat_policy_factory", policy_factory)
    monkeypatch.setattr(solo, "monotonic", lambda: clock)
    monkeypatch.setattr(solo, "sleep", sleep)
    monkeypatch.setattr(solo, "OfficialSoloTransport", lambda page, **_: SimpleNamespace(
        match_url=page.url, _check=lambda: None,
    ))
    monkeypatch.setattr(solo, "AttachedFrames", lambda *_args, **_kwargs: SimpleNamespace(
        close=lambda: None, after_action=None, expire_quote=None,
        resume_advanced_turn=None, winner=1,
    ))
    monkeypatch.setattr(solo, "run_watcher", watcher)

    queued = []

    def queue_next(transport):
        assert not (tmp_path / "match").exists()
        assert (tmp_path / "completed-match").read_text() == transport.match_url
        queued.append(transport.match_url)
        if queue_pending:
            raise solo.PerceptionError("matchmaking has not loaded")

    monkeypatch.setattr(solo, "_queue_next_match", queue_next)
    result = solo.main([
        "--play", "--policy", "v13", "--no-handoff", "--replay-dir", str(tmp_path / "replays"),
    ])
    if board_pending:
        assert result == ATTACH_RETRY_EXIT
        assert queued == []
        assert (tmp_path / "completed-match").read_text() == finished_url
        assert (tmp_path / "queued").exists()
        return
    assert result == (REQUEUE_RETRY_EXIT if queue_pending else QUEUED_EXIT if repeat else 0)
    assert queued == ([url] if repeat else [])
    packed = list((tmp_path / "replays").glob("*.jsonl.gz"))
    assert len(packed) == int(not resume_queue)
    assert (tmp_path / "review").exists() == (repeat and not resume_queue)
    if repeat and not resume_queue:
        assert (tmp_path / "review").read_text() == str(packed[0].resolve())
    assert not (tmp_path / "match").exists()
    assert (tmp_path / "completed-match").exists() == repeat
    assert (tmp_path / "queued").exists() == (repeat and not queue_pending)


@pytest.mark.parametrize("promotion", [False, True])
def test_finished_browser_match_queues_on_the_same_page(promotion, capsys):
    match = "https://colonist.io/#finished"

    class Page:
        url = match
        clicks = 0

        def get_by_role(self, role, *, name, exact):
            assert (role, name, exact) == ("button", "Play", True)
            return SimpleNamespace(click=self.play, count=lambda: 1)

        def get_by_text(self, text, *, exact=None):
            if hasattr(text, "fullmatch"):
                assert text.fullmatch("Finished 7/10 placement games.")
                return SimpleNamespace(is_visible=lambda: False)
            assert exact
            if text == "How is your experience?":
                return SimpleNamespace(is_visible=lambda: False)
            if text == "Explore new worlds":
                return SimpleNamespace(
                    is_visible=lambda: promotion and self.clicks == 1,
                    locator=lambda _: SimpleNamespace(get_by_role=self.get_by_role),
                )
            assert text == "Searching for opponents..."
            return SimpleNamespace(is_visible=lambda: self.url == solo.DEFAULT_URL)

        def play(self, *, timeout):
            self.clicks += 1
            if self.clicks == 1 + promotion:
                self.url = solo.DEFAULT_URL

    page = Page()
    solo._queue_next_match(SimpleNamespace(page=page, match_url=match))
    assert page.url == solo.DEFAULT_URL
    assert page.clicks == (2 if promotion else 1)
    trace = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [row["control"] for row in trace if row["event"] == "click"] == (
        ["scoreboard_play", "promotion_play"] if promotion else ["scoreboard_play"]
    )
    assert trace[-1]["searching"]


@pytest.mark.parametrize("scenario", [
    "queue", "queue pending twice", "blocked twice", "ambiguous", "next match resets retry", "attachment budget",
])
def test_repeat_bridge_restarts_after_queue_or_one_recoverable_failure(monkeypatch, tmp_path, scenario):
    import asyncio

    from catan_bot.adapters.colonist import bridge
    from catan_bot.adapters.colonist.bridge_worker import (
        ATTACH_RETRY_EXIT, BLOCKED_INPUT_EXIT, QUEUED_EXIT, REPEAT_ENV, REQUEUE_RETRY_EXIT, RETRY_ENV, WorkerCheckpoint,
    )

    exits = {
        "queue": (QUEUED_EXIT, 0),
        "blocked twice": (BLOCKED_INPUT_EXIT, BLOCKED_INPUT_EXIT),
        "queue pending twice": (REQUEUE_RETRY_EXIT, REQUEUE_RETRY_EXIT),
        "ambiguous": (2,),
        "next match resets retry": (BLOCKED_INPUT_EXIT, QUEUED_EXIT, BLOCKED_INPUT_EXIT, 0),
        "attachment budget": (ATTACH_RETRY_EXIT,) * 4,
    }[scenario]

    async def run():
        commands = asyncio.Queue()
        idle = asyncio.Event()
        idle.set()
        started = []
        checkpoint = WorkerCheckpoint(tmp_path)
        if scenario == "queue":
            from catan_bot.adapters.colonist.archive import MatchArchive

            archive = MatchArchive(tmp_path, "https://colonist.io/#finished", seat=0, policy="v13")
            archive.record("game_end", {"winner": 1})
            checkpoint.write(checkpoint.review, str(archive.finish()))

        async def launch(*args, env, **kwargs):
            code = exits[len(started)]
            started.append((env[REPEAT_ENV], env[RETRY_ENV]))

            async def wait():
                if len(started) == len(exits):
                    asyncio.get_running_loop().call_later(0.01, commands.put_nowait, "q")
                return code

            return SimpleNamespace(wait=wait, returncode=code)

        monkeypatch.setattr(bridge.asyncio, "create_subprocess_exec", launch)
        monkeypatch.setattr(bridge, "_ATTACH_RETRY_DELAYS", (0, 0, 0))
        await asyncio.wait_for(
            bridge._run_worker(
                SimpleNamespace(worker_released=idle), "ws://fixture", checkpoint,
                (), commands, repeat=True,
            ),
            timeout=2,
        )
        assert started == [("1", "1")] * len(exits)
        if scenario == "queue":
            import json

            review, = tmp_path.glob("*.review.json")
            assert json.loads(review.read_text())["result"]["winner"] == 1
            assert not checkpoint.review.exists()

    asyncio.run(run())


def test_v13_exits_before_attaching_if_native_worker_cannot_start(monkeypatch, capsys):
    def warm_worker():
        raise ValueError("Compact256 could not start")

    @contextmanager
    def policy_factory(*_):
        yield lambda _: SimpleNamespace(warm_workers=warm_worker)

    def attach(_):
        pytest.fail("browser attachment started before V13 verified its worker")

    monkeypatch.setattr(solo, "seat_policy_factory", policy_factory)
    monkeypatch.setattr(solo, "_official_match", attach)
    with pytest.raises(SystemExit) as error:
        solo.main(["--play", "--policy", "v13", "--no-handoff"])

    assert error.value.code == 2
    assert "Compact256 could not start" in capsys.readouterr().err


def test_bridge_resume_clears_empty_unposted_trade_panel_on_the_guests_turn(monkeypatch):
    from dataclasses import replace

    from catan_bot.adapters.colonist.canvas_ledger import CanvasComposer

    scene = _scene("board")
    players = tuple(
        CanvasPlayer(color, color == "red", points, 0, 0, 0, points)
        for color, points in (("red", 0), ("blue", 1), ("orange", 0), ("green", 1))
    )
    board_ledger = CanvasLedger("Place Settlement", "red", (19,) * 5, 25, players, ZERO)
    ledger = replace(board_ledger, composer=CanvasComposer(ZERO, ZERO, (), ()))
    transport = SimpleNamespace(
        timeout_ms=500, _check=lambda: None,
        page=SimpleNamespace(evaluate=lambda script: script == INSTALL_RENDER_OBSERVER),
        read_attached_frame=lambda: (ledger, scene),
    )
    reader = AttachedFrames(transport, 0, normal=True)
    closed = []

    def close(current, give, receive, **_):
        nonlocal ledger
        assert current is ledger and give == receive == ZERO
        closed.append(current.composer)
        ledger = board_ledger

    monkeypatch.setattr(reader, "_close_trade_draft", close)
    policy = SimpleNamespace(act=lambda view: view.legal_actions[0])
    assert reader.resume_policy(policy, clear_expired_draft=True) is reader.market
    assert closed == [CanvasComposer(ZERO, ZERO, (), ())]


def test_unresolved_action_waits_for_a_different_turn_before_recovering(monkeypatch):
    from catan_bot.adapters.colonist import attached_frames

    players = tuple(
        CanvasPlayer(color, color == "red", 0, 0, 0, 0, 0)
        for color in ("red", "blue", "orange", "green")
    )
    ledgers = iter(
        CanvasLedger("Roll Dice", color, (19,) * 5, 25, players)
        for color in ("red", "red", "blue")
    )
    board = object()
    before = SimpleNamespace(player_id=0, board=board, context=SimpleNamespace(turn_owner=0))
    ready = SimpleNamespace(
        player_id=0, board=board, context=SimpleNamespace(kind="PLAY_TURN", turn_owner=1),
    )
    policy = object()

    def resume(candidate, *, verify_handoff, clear_expired_draft, on_wait):
        assert candidate is policy and clear_expired_draft
        verify_handoff(ready)
        return candidate

    reader = SimpleNamespace(
        seat=0, transport=SimpleNamespace(read_ledger=lambda: next(ledgers)), resume_policy=resume,
    )
    waits = []
    monkeypatch.setattr(attached_frames, "sleep", lambda _: None)
    assert AttachedFrames.resume_advanced_turn(reader, policy, before, on_wait=waits.append) is policy
    assert waits == ["waiting for an opponent's new turn"] * 2


@pytest.mark.parametrize("draft_entered", [True, False])
def test_recovery_closes_the_exact_retained_offer_and_resumes_the_same_turn(monkeypatch, draft_entered):
    from dataclasses import replace

    from catan_bot.adapters.colonist import attached_frames
    from catan_bot.adapters.colonist.canvas_ledger import CanvasComposer, CanvasOffer

    give, receive = (1, 0, 0, 0, 0), (0, 1, 0, 0, 0)
    action = Action("OFFER_TRADE", give=give, receive=receive)
    players = tuple(
        CanvasPlayer(color, color == "red", 0, 0, 0, 0, 0)
        for color in ("red", "blue", "orange", "green")
    )
    settled = CanvasLedger("Your Turn", "red", (11, 12, 13, 14, 15), 25, players, give, ZERO)
    draft = CanvasComposer(give, receive, (), ()) if draft_entered else CanvasComposer(ZERO, ZERO, (), ())
    retained = replace(settled, composer=draft)
    posted = replace(retained, offers=(CanvasOffer("red", give, receive, (), row_id="row-1"),))
    frames = iter((posted, retained, settled))
    before = SimpleNamespace(
        player_id=0, board=object(), context=SimpleNamespace(kind="PLAY_TURN", turn_owner=0),
        buildings=(), roads=(), robber_tile=2, hand=give, development=ZERO,
    )
    policy, closed = object(), []

    def resume(candidate, *, verify_handoff, **_):
        assert closed == [(retained, give, receive)]
        verify_handoff(before)
        return candidate

    reader = SimpleNamespace(
        seat=0, _sample=(None, settled), transport=SimpleNamespace(read_ledger=lambda: next(frames)),
        resume_policy=resume, _close_trade_draft=lambda *args: closed.append(args),
    )
    monkeypatch.setattr(attached_frames, "sleep", lambda _: None)
    assert AttachedFrames.resume_advanced_turn(reader, policy, before, action=action) is policy


def test_incoming_trade_recovery_resumes_the_guests_own_roll(monkeypatch):
    from catan_bot.adapters.colonist import attached_frames
    from catan_bot.adapters.colonist.canvas_ledger import CanvasOffer

    players = tuple(
        CanvasPlayer(color, color == "red", 0, 0, 0, 0, 0)
        for color in ("red", "blue", "orange", "green")
    )
    offer = CanvasOffer("blue", (1, 0, 0, 0, 0), (0, 1, 0, 0, 0), (), row_id="row-1")
    visible = CanvasLedger("Answer Trade", "red", (19,) * 5, 25, players, ZERO, ZERO, offers=(offer,))
    ready = CanvasLedger("Roll Dice", "red", (19,) * 5, 25, players, ZERO, ZERO)
    ledgers = iter((visible, ready))
    board = object()
    before = SimpleNamespace(player_id=0, board=board, context=SimpleNamespace(turn_owner=1))
    after = SimpleNamespace(
        player_id=0, board=board, context=SimpleNamespace(kind="PLAY_TURN", turn_owner=0),
    )
    policy = object()

    def resume(candidate, *, verify_handoff, **_):
        assert candidate is policy
        verify_handoff(after)
        return candidate

    reader = SimpleNamespace(
        seat=0, _sample=(None, ready), transport=SimpleNamespace(read_ledger=lambda: next(ledgers)),
        resume_policy=resume,
    )
    waits = []
    monkeypatch.setattr(attached_frames, "sleep", lambda _: None)
    action = Action("ACCEPT_TRADE", offer_id="row-1")
    assert AttachedFrames.resume_advanced_turn(reader, policy, before, action=action, on_wait=waits.append) is policy
    assert len(waits) == 1


def test_handback_discards_stale_intent_and_rechecks_the_attached_board():
    scene = _scene("board")
    players = tuple(
        CanvasPlayer(color, color == "red", points, 0, 0, 0, points)
        for color, points in (("red", 0), ("blue", 1), ("orange", 0), ("green", 1))
    )
    ledger = CanvasLedger("Place Settlement", "red", (19,) * 5, 25, players, ZERO)
    transport = SimpleNamespace(
        timeout_ms=500,
        _check=lambda: None,
        _check_read=lambda: None,
        page=SimpleNamespace(evaluate=lambda script: script == INSTALL_RENDER_OBSERVER),
        read_attached_frame=lambda: (ledger, scene),
    )
    reader = AttachedFrames(transport, 0, normal=True)
    before = reader.read(reader.capture_evidence()).capture.observation
    reader.intent = object()
    seen = []
    policy = SimpleNamespace(act=lambda view: view.legal_actions[0])

    assert reader.resume_policy(policy, verify_handoff=seen.append) is reader.market
    (after,) = seen
    assert reader.intent is None
    assert (after.board, after.player_id) == (before.board, before.player_id)
    assert after.context.version > before.context.version
    assert after.legal_actions == before.legal_actions


@pytest.mark.parametrize("winner", ("red", "blue"))
def test_attached_game_end_requires_the_visible_winning_score(winner):
    scene = _scene("board")
    position = read_attached_position(scene)
    added = (7, 13, 18, 25, 31, 42, 50)
    for vertex in added if winner == "red" else added[:-1]:
        x, y = position.vertex_points[vertex]
        scene.append({
            "path": [0, 300 + vertex],
            "name": f"city_{winner}" if vertex in (7, 13) else f"settlement_{winner}",
            "point": [x - 14.83, y - 19.28],
            "bounds": [x - 14.83, y - 19.28, 29.66, 29.66],
            "alpha": 1,
        })
    players = (
        CanvasPlayer("red", True, 9 if winner == "red" else 0, 0, int(winner == "red"), 0, 0),
        CanvasPlayer("blue", False, 1 if winner == "red" else 9, 0, int(winner == "blue"), 0, 1),
        CanvasPlayer("orange", False, 0, 0, 0, 0, 0),
        CanvasPlayer("green", False, 1, 0, 0, 0, 1),
    )
    ledger = CanvasLedger(
        "Game End", winner, (19,) * 5, 24, players, ZERO, (0, 0, 0, 0, int(winner == "red")),
        winner_color=winner, winner_score=10 if winner == "blue" else None,
    )
    transport = SimpleNamespace(
        _check=lambda: "https://colonist.io",
        page=SimpleNamespace(evaluate=lambda script: script == INSTALL_RENDER_OBSERVER),
        read_attached_frame=lambda: (ledger, scene),
    )
    reader = AttachedFrames(transport, 0, normal=True)
    assert reader.read(reader.capture_evidence()).capture.observation.context.kind == "GAME_END"
    assert (reader.winner, reader.winner_score) == ((0, 10) if winner == "red" else (1, 10))
