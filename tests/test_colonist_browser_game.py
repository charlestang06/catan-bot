"""Drive an independent simulator through real browser inputs on a local fixture."""

import html
import json
import os
import subprocess
import sys
from collections import Counter
from dataclasses import asdict, replace
from itertools import combinations_with_replacement
from pathlib import Path
from time import monotonic, sleep
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from catan_bot.adapters.calibration import ScreenCalibration
from catan_bot.adapters.colonist import autoplay, solo
from catan_bot.adapters.colonist.autoplay import watch_seat
from catan_bot.adapters.colonist.browser import PlaywrightTransport
from catan_bot.adapters.colonist.canvas_ledger import READ_LEDGER, parse_ledger
from catan_bot.adapters.colonist.canvas_turn import CanvasReceipts
from catan_bot.adapters.colonist.rendered import RenderedFixtureReader
from catan_bot.adapters.colonist.solo import OfficialSoloTransport
from catan_bot.adapters.colonist.staged_execution import StagedBrowserAdapter
from catan_bot.adapters.colonist.transitions import COMMIT_ACTIONS
from catan_bot.adapters.colonist.ui import UIControl, UIState, UITradeResponse, UITradeRow
from catan_bot.adapters.errors import InputNotDispatched, PerceptionError, PerceptionPending
from catan_bot.adapters.observation_io import observation_to_dict
from catan_bot.contracts import DEVELOPMENT_CARDS, RESOURCES, Action, VisibleEvent
from catan_bot.dynamic_market import Market
from catan_bot.dynamic_play import dynamic_v9_player
from catan_bot.opponents import HeuristicPolicy
from catan_bot.simulator import FourPlayerGame

ORIGIN = "http://127.0.0.1:8765"
pytestmark = pytest.mark.skipif(
    os.environ.get("CATAN_BOT_BROWSER_GAME", os.environ.get("COLONIST_RL_BROWSER_GAME")) != "1",
    reason="opt-in local browser scenarios",
)


def render_frame(route, view, ui, links, stages=(), controls=(), outcome="Playing"):
    frame = {
        "format": "colonist-rl.rendered-browser-frame",
        "version": 1,
        "observation": observation_to_dict(view),
        "ui": asdict(ui),
        "stages": stages,
        "controls": [asdict(control) for control in controls],
    }
    links_html = "".join(
        f'<a data-browser-control="{control}" href="{href}">{html.escape(label)}</a>'
        for control, href, label in links
    )
    route.fulfill(
        content_type="text/html",
        body=f"""<!doctype html><meta charset="utf-8"><title>Browser game fixture</title>
        <link rel="icon" href="data:,">
        <style>
            body {{ font: 14px system-ui; }}
            nav {{ display: grid; grid-template-columns: repeat(9, 1fr); gap: 4px; }}
            a {{ text-align: center; background: #ddd; padding: 3px; color: #222; }}
            pre {{ height: 48px; overflow: auto; }}
        </style><p>{outcome}</p><nav>{links_html}</nav>
        <pre id="browser-observation">{html.escape(json.dumps(frame))}</pre>""",
    )


@pytest.fixture
def browser_page(request):
    playwright = pytest.importorskip("playwright.sync_api")
    channel = os.environ.get(
        "CATAN_BOT_BROWSER_CHANNEL", os.environ.get("COLONIST_RL_BROWSER_CHANNEL")
    )
    traces = os.environ.get("CATAN_BOT_BROWSER_TRACES")
    with (
        playwright.sync_playwright() as runtime,
        runtime.chromium.launch(headless=True, channel=channel) as browser,
    ):
        context = browser.new_context(viewport={"width": 920, "height": 480})
        if traces:
            trace_dir = Path(traces)
            trace_dir.mkdir(parents=True, exist_ok=True)
            context.tracing.start(
                screenshots=os.environ.get("CATAN_BOT_BROWSER_SCREENSHOTS", "1") == "1",
                snapshots=True,
            )
        try:
            yield context.new_page()
        finally:
            if traces:
                context.tracing.stop(path=trace_dir / f"{request.node.name}.zip")
            context.close()


class FixtureTransport(PlaywrightTransport):
    def click(self, x, y):
        # Every fixture control is a navigation. Finish loading its document
        # before the next evidence capture can sample it.
        with self.page.expect_navigation(wait_until="load"):
            super().click(x, y)

    def screenshot(self):
        from playwright.sync_api import Error, TimeoutError

        url = self.page.url
        try:
            return super().screenshot()
        except Error as error:
            if self.page.url != url or (
                not isinstance(error, TimeoutError)
                and "Unable to capture screenshot" not in str(error)
            ):
                raise
            # Recover a compositor failure by capturing the same page again.
            # No input is repeated, and the reader still checks capture stability.
            self.page.bring_to_front()
            return super().screenshot()


def adapter_for(page):
    transport = FixtureTransport(page, timeout_ms=20000)
    return StagedBrowserAdapter(
        transport=transport,
        reader=RenderedFixtureReader(transport),
        calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
        authorized=True,
        enabled=True,
        poll_interval=0,
    )


@pytest.mark.parametrize("winner", [None, 0])
def test_full_game_watcher_requires_verified_winner_at_action_limit(monkeypatch, capsys, winner):
    args = SimpleNamespace(policy="v9", model_factory=None, seat=0, actions=1, idle_timeout=1)
    receipt = SimpleNamespace(
        status="committed", action=Action("END_TURN"), starting_version=1, reason=None
    )
    monkeypatch.setattr(autoplay, "StagedBrowserAdapter", lambda **kwargs: object())
    monkeypatch.setattr(autoplay, "watch_seat", lambda *args, **kwargs: iter((receipt,)))
    result = autoplay.run_watcher(
        args, None, None, require_all=True, terminal_winner=lambda: winner, terminal_score=lambda: 10
    )
    report = json.loads(capsys.readouterr().out.splitlines()[-1])
    if winner is None:
        assert result == 2
        assert report["status"] == "incomplete"
        assert report["reason"] == "action limit reached before a verified final score"
    else:
        assert result == 0
        assert report == {"status": "game_end", "winner": winner, "committed": 1, "winner_score": 10}


def test_watcher_refreshes_a_transient_capture_before_any_input(monkeypatch):
    game = FourPlayerGame()
    view = game.reset(7)
    seat = view.player_id
    action = view.legal_actions[0]
    attempts = []
    monkeypatch.setattr(autoplay, "sleep", lambda _: None)

    def play(current):
        attempts.append(None)
        if len(attempts) == 1:
            raise PerceptionPending("the rendered ledger changed during screenshot capture")
        return SimpleNamespace(status="committed", action=current.act(view))

    adapter = SimpleNamespace(
        observe=lambda: SimpleNamespace(capture=SimpleNamespace(observation=view)),
        play_action=play,
    )
    policy = SimpleNamespace(act=lambda _: action)
    (result,) = tuple(watch_seat(adapter, policy, seat=seat, max_actions=1, idle_timeout=2))
    assert result.action == action
    assert len(attempts) == 2


def test_human_handoff_panel_requires_a_real_resume_click(browser_page):
    from catan_bot.adapters.colonist.handoff import _PANEL, _PANEL_ID

    browser_page.set_content('<button id="game-control" onclick="this.textContent = \'Rolled\'">Roll</button>')
    panel = {
        "id": _PANEL_ID, "matchUrl": browser_page.url, "action": "Roll the dice",
        "instruction": "Check the board first.",
        "reason": "Waiting for the dice", "error": "",
    }
    assert not browser_page.evaluate(_PANEL, panel)
    assert browser_page.get_by_text("Roll the dice", exact=True).is_visible()
    browser_page.get_by_role("button", name="Roll", exact=True).click()
    assert browser_page.get_by_role("button", name="Rolled").is_visible()
    browser_page.evaluate("(id) => document.getElementById(id).shadowRoot.querySelector('button').click()",
                          _PANEL_ID)
    assert not browser_page.evaluate(_PANEL, panel)
    browser_page.get_by_role("button", name="Resume bot").click()
    assert browser_page.evaluate(_PANEL, panel)
    assert not browser_page.evaluate(_PANEL, panel)


@pytest.mark.parametrize(
    ("failure", "manual_start"),
    [
        ("lobby count", False),
        ("roster", False),
        ("navigation", False),
        ("disconnect banner", False),
        ("remount", False),
        ("changed partial roster", False),
        ("roster", True),
        ("human opponent", True),
    ],
)
def test_official_solo_guard_verifies_match_identity(browser_page, failure, manual_start):
    from catan_bot.adapters.colonist.browser import DEFAULT_URL

    count = 2 if failure == "lobby count" else 3
    bot_rows = "".join(
        f'<div><span class="username-unit">{name}</span>'
        f'<div class="avatarAndPoints-unit"><button aria-haspopup="dialog">'
        f'<img alt="{avatar}"></button></div></div>'
        for name, avatar in zip(
            ("A", "B", "C"),
            ("bot", "bot", "Player avatar" if failure == "human opponent" else "bot"),
            strict=True,
        )
    )
    match = (
        '<canvas id="game-canvas" onclick="document.title = \'clicked\'"></canvas>'
        '<div id="ui-game">' + bot_rows + '<div><div class="currentUser-unit"></div>'
        '<div class="avatarAndPoints-unit"><button aria-haspopup="dialog">'
        '<img alt="Player avatar"></button></div></div>'
        "</div>"
    )
    membership = """
        <div role="dialog" id="membership"><h2>Become a Member!</h2>
          <button aria-label="Close" onclick="this.parentElement.remove()">×</button>
          <button onclick="document.title = 'opened store'">Go to Store</button>
        </div>
    """ if failure == "navigation" else ""
    banner = """
        <div id="top-notification-container"
             style="position: fixed; left: 0; top: 0; z-index: 10; width: 150px; height: 40px">
          <div>Disconnected from 4 player game with id: old</div>
        </div>
    """ if failure == "disconnect banner" else ""
    lobby = f"""
        <div role="dialog" id="news"><h2>New Update v333</h2>
          <button aria-label="Close notice" onclick="this.parentElement.remove()">×</button>
        </div>
        {membership}
        {banner}
        <button id="login" onclick="document.querySelector('#guest').hidden = false;
          document.querySelector('#top-notification-container')?.remove();">Login</button>
        <button id="guest" hidden onclick="this.hidden = true;
          document.querySelector('#login').remove();">Continue as Guest</button>
        <button aria-pressed="false" onclick="this.setAttribute('aria-pressed', 'true')">
          <img alt="Bots">Bots
        </button>
        <div class="cardsList-unit">
          <div class="card-unit" onclick="this.classList.add('selected-unit')">
            <h3>4 Player</h3>
            <div><img alt="Players"><span>1</span></div>
            <div><img alt="bot"><span>{count}</span></div>
          </div>
          <div class="card-unit"><h3>4 Player</h3></div>
        </div>
        <button onclick="if ((!document.querySelector('#login, #news, #membership'))
          || this.dataset.manual) {{
          location.hash = 'solo'; document.body.innerHTML = match; }}">
          Start Game
        </button>
        <script>const match = {json.dumps(match)};</script>
    """
    # Intercept the official origin locally so CI never contacts the site.
    browser_page.route(
        "**/*",
        lambda route: (
            route.fulfill(content_type="text/html", body=f"<!doctype html>{lobby}")
            if route.request.url == DEFAULT_URL
            else route.abort()
        ),
    )
    browser_page.goto(DEFAULT_URL)
    transport = PlaywrightTransport(browser_page)
    if manual_start:
        browser_page.evaluate(
            """setTimeout(() => {
                const start = [...document.querySelectorAll('button')]
                    .find(button => button.textContent.trim() === 'Start Game');
                start.dataset.manual = 'true';
                start.click();
            }, 200)"""
        )
    solo = OfficialSoloTransport.launch(transport, manual_start=manual_start)
    assert solo.screenshot().startswith(b"\x89PNG")
    assert solo.roster == ("A", "B", "C")
    if failure in ("lobby count", "human opponent"):
        return
    if failure in ("remount", "changed partial roster"):
        seats = browser_page.locator('.avatarAndPoints-unit button')
        seats.nth(2).evaluate("(button) => { button.hidden = true }")
        if failure == "remount":
            canvas = browser_page.locator("#game-canvas")
            with pytest.raises(PerceptionPending, match="roster is still rendering"):
                solo.read_ledger()
            with pytest.raises(InputNotDispatched):
                solo.click(20, 20)
            assert browser_page.title() == ""
            seats.nth(2).evaluate("(button) => { button.hidden = false }")
            canvas.evaluate("(el) => { el.hidden = true }")
            with pytest.raises(PerceptionPending, match="canvas is still rendering"):
                solo.read_ledger()
            with pytest.raises(InputNotDispatched):
                solo.click(20, 20)
            assert browser_page.title() == ""
            canvas.evaluate("(el) => { el.hidden = false }")
            solo.click(20, 20)
            assert browser_page.title() == "clicked"
            return
        browser_page.get_by_text("A", exact=True).evaluate("(el) => { el.textContent = 'D' }")
        message = "live roster"
    elif failure == "roster":
        browser_page.locator('.username-unit').first.evaluate(
            "(el) => { el.textContent = 'B' }"
        )
        message = "live roster"
    else:
        browser_page.evaluate("location.hash = 'another-game'")
        message = "original official bot match"
    with pytest.raises(PerceptionError, match=message):
        solo.click(20, 20)
    assert browser_page.title() == ""


def test_attach_captures_only_the_requested_solo_tab_and_leaves_it_open(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    from catan_bot.adapters.colonist.browser import DEFAULT_URL

    profile = tmp_path / "browser"
    match_url = f"{DEFAULT_URL}#solo"
    match = """
      <canvas id="game-canvas"></canvas>
      <div id="ui-game">
        <div><span class="username-fixture">A</span>
          <div class="avatarAndPoints-fixture"><button aria-haspopup="dialog">
            <img alt="bot"></button></div></div>
        <div><span class="username-fixture">B</span>
          <div class="avatarAndPoints-fixture"><button aria-haspopup="dialog">
            <img alt="bot"></button></div></div>
        <div><span class="username-fixture">C</span>
          <div class="avatarAndPoints-fixture"><button aria-haspopup="dialog">
            <img alt="bot"></button></div></div>
        <div><span class="currentUser-fixture"></span>
          <div class="avatarAndPoints-fixture"><button aria-haspopup="dialog">
            <img alt="Player avatar"></button></div></div>
      </div>
    """
    with playwright.sync_playwright() as runtime, subprocess.Popen(
        [
            runtime.chromium.executable_path,
            "--headless",
            "--disable-background-networking",
            "--no-first-run",
            "--remote-debugging-address=127.0.0.1",
            "--remote-debugging-port=0",
            f"--user-data-dir={profile}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            port_file = profile / "DevToolsActivePort"
            deadline = monotonic() + 10
            while not port_file.exists() and process.poll() is None and monotonic() < deadline:
                sleep(0.05)
            assert port_file.exists(), "dedicated Chromium never opened its debugging port"
            port = port_file.read_text().splitlines()[0]
            browser = runtime.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
            context = browser.contexts[0]
            page = context.pages[0]
            context.route(
                "**/*",
                lambda route: (
                    route.fulfill(content_type="text/html", body=f"<!doctype html>{match}")
                    if route.request.url == DEFAULT_URL
                    else route.abort()
                ),
            )
            page.goto(match_url)
            target = tmp_path / "attached.png"

            def capture(*urls):
                return subprocess.run(
                    [sys.executable, "-m", "catan_bot.adapters.colonist",
                     "--capture", str(target), "--attach", port, *urls],
                    check=False, capture_output=True, text=True, timeout=15,
                )

            wrong_tab = capture(f"{DEFAULT_URL}#another")
            assert wrong_tab.returncode == 2
            assert "exactly one open tab" in wrong_tab.stderr
            assert not target.exists()
            result = capture()
            assert result.returncode == 0, result.stderr
            assert target.read_bytes().startswith(b"\x89PNG")
            assert page.locator("#game-canvas").is_visible()
            assert process.poll() is None

            duplicate = context.new_page()
            duplicate.goto(match_url)
            duplicate_result = capture()
            assert duplicate_result.returncode == 2
            assert "exactly one visible Colonist game tab" in duplicate_result.stderr
            assert not duplicate.is_closed()
            duplicate.close()

            page.locator('img[alt="bot"]').first.evaluate("(image) => image.alt = 'Player avatar'")
            mixed = capture(match_url)
            assert mixed.returncode == 0, mixed.stderr
            assert page.locator("#game-canvas").is_visible()
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()


@pytest.mark.parametrize(
    ("prompt", "turn_color", "points", "allowed"),
    [
        ("Place Settlement", "red", 0, True),
        ("Place Settlement", "red", 1, False),
        ("Place Settlement", "blue", 0, False),
        ("Your Turn", "red", 0, False),
    ],
)
def test_attach_for_play_requires_the_guests_first_settlement(prompt, turn_color, points, allowed):
    ledger = SimpleNamespace(
        prompt=prompt, turn_color=turn_color,
        players=(SimpleNamespace(guest=True, color="red", points=points),),
    )
    transport = SimpleNamespace(read_ledger=lambda: ledger, timeout_ms=10_000)
    if allowed:
        OfficialSoloTransport.require_first_placement(transport)
    else:
        with pytest.raises(PerceptionError, match="first settlement"):
            OfficialSoloTransport.require_first_placement(transport)


def test_attach_waits_for_the_guests_first_placement_after_loading():
    players = (SimpleNamespace(guest=True, color="red", points=0),)
    ledgers = iter(
        [
            PerceptionPending("the official match is reconnecting"),
            SimpleNamespace(prompt="Connected to game", turn_color="red", players=players),
            SimpleNamespace(prompt="Place Road", turn_color="blue", players=players),
            SimpleNamespace(prompt="Place Settlement", turn_color="red", players=players),
        ]
    )

    def read_ledger():
        ledger = next(ledgers)
        if isinstance(ledger, Exception):
            raise ledger
        return ledger

    transport = SimpleNamespace(read_ledger=read_ledger, timeout_ms=10_000)
    OfficialSoloTransport.require_first_placement(transport)
    assert next(ledgers, None) is None


def test_browser_read_timeout_keeps_verification_pending():
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    def read_frame(*, include_scene):
        assert include_scene
        raise PlaywrightTimeout("Chrome is busy")

    transport = SimpleNamespace(_read_frame_once=read_frame)
    with pytest.raises(PerceptionPending, match="current match frame"):
        OfficialSoloTransport._read_frame(transport, include_scene=True)



def test_reconnect_uses_only_the_link_for_the_pinned_match(browser_page):
    match = "https://colonist.io/#pinned"
    browser_page.route("https://colonist.io/", lambda route: route.fulfill(
        content_type="text/html",
        body="""<!doctype html>
          <a href="/#reconnectgame=other">Reconnect</a>
          <a href="/#reconnectgame=pinned">Reconnect</a>
          <a href="/#reconnectgame=hidden" hidden>Reconnect</a>""",
    ))
    browser_page.goto(solo.DEFAULT_URL)
    assert not solo._resume_disconnected_match(browser_page, "https://colonist.io/#hidden")
    assert browser_page.url == solo.DEFAULT_URL

    assert solo._resume_disconnected_match(browser_page, match)
    assert browser_page.url == "https://colonist.io/#reconnectgame=pinned"
    assert solo._resume_disconnected_match(browser_page, match)
    assert not solo._resume_disconnected_match(browser_page, "https://colonist.io/#other")


@pytest.mark.parametrize("placement_dialog", [False, True])
def test_repeat_uses_play_from_the_scoreboard_and_promotion(browser_page, placement_dialog):
    match = "https://colonist.io/#finished"
    placement_html = """
        <div id="placement">
          <p>Finished 7/10 placement games.</p>
          <p>Play 3 more games to appear in the Leaderboards.</p>
          <div><button id="continue-placement">Continue</button></div>
        </div>
    """ if placement_dialog else ""
    hide_score = "hidden" if placement_dialog else ""
    browser_page.route("https://colonist.io/", lambda route: route.fulfill(
        content_type="text/html",
        body=f"""<!doctype html>
          <div id="score" {hide_score}><p>Well Played!</p><button id="next">Play</button></div>
          {placement_html}
          <button onclick="document.body.replaceChildren()">Continue</button>
          <dialog id="promo"><h2>Explore new worlds</h2><button id="queue">Play</button></dialog>
          <h2 id="search" hidden>Searching for opponents...</h2>
          <script>
            document.querySelector('#continue-placement')?.addEventListener('click', () => {{
              placement.hidden = true;
              score.hidden = false;
            }});
            next.onclick = () => promo.showModal();
            queue.onclick = () => {{
              history.replaceState(null, "", "/");
              promo.close();
              score.hidden = true;
              search.hidden = false;
            }};
          </script>""",
    ))
    browser_page.goto(match)

    solo._queue_next_match(SimpleNamespace(page=browser_page, match_url=match))

    assert browser_page.url == solo.DEFAULT_URL
    assert browser_page.get_by_text("Searching for opponents...", exact=True).is_visible()


@pytest.mark.parametrize("survey_already_open", [False, True])
def test_repeat_dismisses_a_postgame_rating_survey(browser_page, survey_already_open):
    match = "https://colonist.io/#finished"
    open_survey = "survey.showModal();" if survey_already_open else ""
    browser_page.route("https://colonist.io/", lambda route: route.fulfill(
        content_type="text/html",
        body=f"""<!doctype html>
          <button id="next">Play</button>
          <dialog id="survey">
            <h2><span>How is your experience?</span><button id="dismiss" aria-label="Close"></button></h2>
          </dialog>
          <h2 id="search" hidden>Searching for opponents...</h2>
          <script>
            next.onclick = () => survey.showModal();
            dismiss.onclick = () => {{
              history.replaceState(null, "", "/");
              survey.close();
              next.hidden = true;
              search.hidden = false;
            }};
            {open_survey}
          </script>""",
    ))
    browser_page.goto(match)

    solo._queue_next_match(SimpleNamespace(page=browser_page, match_url=match))

    assert browser_page.url == solo.DEFAULT_URL
    assert browser_page.get_by_text("Searching for opponents...", exact=True).is_visible()


def test_public_ledger_reads_zero_and_visible_counters(browser_page):
    def icon(name):
        return f'<img src="https://example.invalid/{name}.hash.svg">'

    def counter(asset, count):
        return f"<div>{icon(asset)}<span>{count}</span></div>"

    def player(color, guest):
        alt = "Player avatar" if guest else "bot"
        current = 'class="currentUser-fixture"' if guest else ""
        resource_counter = counter(
            "card_rescardoverlimit" if color == "blue" else "card_rescardback",
            8 if color == "blue" else 3,
        )
        road_counter = counter(
            "icon_longest_road_highlight" if color == "green" else "icon_longest_road",
            5 if color == "green" else 2,
        )
        return f"""
            <div>
              <div><div {current}></div><div class="avatarAndPoints-fixture">
                <button aria-haspopup="dialog"><span class="{color}-fixture">
                  <img alt="{alt}">
                </span></button>
                <span class="victoryPoints-fixture">2</span>
              </div></div>
              <div>{resource_counter}{counter("card_devcardback", 0)}</div>
              <div>{counter("icon_largest_army", 0)}{road_counter}</div>
            </div>
        """

    bank = "".join(
        counter(f"card_{asset}", count)
        for asset, count in zip(
            ("lumber", "brick", "wool", "grain", "ore", "devcardback"),
            (14, 0, 15, 18, 18, 24),
            strict=True,
        )
    )
    seats = "".join(player(color, color == "red") for color in ("orange", "green", "blue", "red"))
    browser_page.route("**/*", lambda route: route.abort())
    browser_page.set_content(f"""
        <div id="ui-game">
          <div class="currentStatus-fixture">
            <span class="red-fixture"><img alt="Player avatar"></span>
            <span class="messageContainer-fixture">Place Settlement</span>
            <span>01:14</span>
          </div>
          <div class="actionButtonContainer-fixture">
            <div class="timer-fixture"><span>00</span>:<span>08</span></div>
            <div class="timer-fixture" style="display:none">00:33</div>
          </div>
          <div id="bank-container"><div class="cardRow-fixture">{bank}</div></div>
          <div id="player-card-inventory">
            <div class="cardContainer-fixture">{icon("card_lumber")}<span>2</span></div>
            <div class="cardContainer-fixture">{icon("card_wool")}<span>1</span></div>
          </div>
          <div class="feedMessage-fixture">
            <span class="messagePart-fixture">Guest used </span>
            <div class="messageWithTooltip-fixture">
              <span>Knight <img alt="Knight" width="14" height="20"></span>
            </div>
          </div>
          <div class="feedMessage-fixture">
            <span class="messagePart-fixture">Chat is being monitored. Please be respectful.</span>
          </div>
          <div class="chatContainer-fixture">
            <div class="feedMessage-fixture">
              <span class="messagePart-fixture">red rolled </span>
              <span class="messagePart-fixture">
                <img alt="dice_6" width="14" height="20">
                <img alt="dice_6" width="14" height="20">
              </span>
            </div>
          </div>
          <div id="action-button-trade-players" class="actionButton-fixture"
               style="position:absolute;left:600px;top:200px;width:40px;height:40px">
            <img class="iconWrapper-fixture"
                 src="https://example.invalid/icon_trade_opponents_check.hash.svg">
          </div>
          <div id="control-marker"
               style="position:absolute;left:614px;top:214px;width:12px;height:12px;background:blue">
          </div>
          {seats}
        </div>
    """)
    raw = browser_page.locator("#ui-game").evaluate(READ_LEDGER)
    raw["status"].extend([
        {"text": "  Place\n Settlement  ", "color": "red"},
        {"text": "", "color": None},
    ])
    ledger = parse_ledger(raw)
    assert len(raw["feed"]) == 2
    assert len(ledger.feed.rows) == 1
    receipts = CanvasReceipts()
    seats_by_color = {player.color: i for i, player in enumerate(ledger.players)}
    named_roster = [{**row, "name": row["color"]} for row in raw["players"]]
    receipts.updated(parse_ledger({**raw, "players": named_roster}), seats_by_color, 1)
    roll = {"tokens": [
        {"kind": "text", "text": "red rolled "},
        {"kind": "icon", "alt": "dice_2"}, {"kind": "icon", "alt": "dice_4"},
    ]}
    changed_feed = [raw["feed"][0], roll, raw["feed"][1]]
    events = receipts.updated(
        parse_ledger({**raw, "players": named_roster, "feed": changed_feed}), seats_by_color, 2,
    )
    assert receipts.turns == 1
    assert events[-1] == VisibleEvent(2, "DICE_ROLL", actor=seats_by_color["red"], count=6)
    assert ledger.turn_seconds == 8
    assert parse_ledger({**raw, "turnClocks": []}).turn_seconds == 74
    assert parse_ledger({**raw, "turnClocks": ["00:08", "00:07"]}).turn_seconds is None
    own_prompt = {**raw, "status": [{"text": "Your Turn", "color": None}]}
    assert parse_ledger(own_prompt).turn_color == "red"
    opponent_prompt = {**raw, "status": [{"text": "Blue is rolling dice", "color": None}]}
    with pytest.raises(PerceptionError, match="player color is missing"):
        parse_ledger(opponent_prompt)
    group_prompt = {**raw, "status": [{"text": "Players Answering Trade", "color": None}]}
    with pytest.raises(PerceptionError, match="player color is missing"):
        parse_ledger(group_prompt)
    assert parse_ledger(group_prompt, previous_turn_color="blue").turn_color == "blue"
    group_prompt["offers"] = [{
        "row_id": "offer", "proposer": "red", "partners": [], "withdraw": [[20, 40]],
        "give": [["card_lumber", "1"]], "receive": [["card_brick", "1"]],
    }]
    assert parse_ledger(group_prompt).turn_color == "red"
    respondent = {**group_prompt, "status": [{"text": "Blue Answering Trade", "color": "blue"}]}
    posted = parse_ledger(respondent)
    assert (posted.prompt, posted.turn_color) == ("Players Answering Trade", "red")
    without_own_offer = parse_ledger({**respondent, "offers": []})
    assert (without_own_offer.prompt, without_own_offer.turn_color) == ("Blue Answering Trade", "blue")
    discarding = {
        **raw, "status": [{"text": "Other Players Discarding", "color": None}],
        "players": [{**row, "name": row["color"]} for row in raw["players"]],
        "feed": [{"tokens": [
            {"kind": "text", "text": "blue rolled "},
            {"kind": "icon", "alt": "dice_2"}, {"kind": "icon", "alt": "dice_5"},
        ]}],
    }
    assert parse_ledger(discarding).turn_color == "blue"
    raw["status"].append({"text": "Place Road", "color": "red"})
    with pytest.raises(PerceptionError, match="turn prompt is not unique"):
        parse_ledger(raw)
    assert ledger.prompt == "Place Settlement"
    assert ledger.turn_color == "red"
    assert ledger.bank == (14, 0, 15, 18, 18)
    assert ledger.deck == 24
    assert ledger.hand == (2, 0, 1, 0, 0)
    trade = next(button for button in ledger.toolbar if button.asset == "icon_trade_opponents_check")
    assert trade.point == (612, 214)
    assert [(t.kind, t.value.strip()) for t in ledger.feed.rows[0].tokens if t.value.strip()] == [
        ("text", "Guest used"), ("text", "Knight"), ("icon", "Knight")
    ]
    assert [(p.color, p.guest, p.cards, p.development, p.road) for p in ledger.players] == [
        ("orange", False, 3, 0, 2),
        ("green", False, 3, 0, 5),
        ("blue", False, 8, 0, 2),
        ("red", True, 3, 0, 2),
    ]
    root = browser_page.locator("#ui-game")
    inventory = root.locator("#player-card-inventory")
    inventory.evaluate(
        """(inventory, markup) => {
            const previous = inventory.firstElementChild;
            const stack = document.createElement('div');
            stack.className = 'cardStackContainer-fixture';
            previous.replaceWith(stack);
            stack.insertAdjacentHTML('beforeend', markup);
            stack.append(previous);
        }""",
        f'<div class="cardContainer-fixture">{icon("card_lumber")}<span>1</span></div>',
    )
    assert parse_ledger(root.evaluate(READ_LEDGER)).hand == (2, 0, 1, 0, 0)
    inventory.locator(".cardStackContainer-fixture").evaluate(
        "(stack) => stack.replaceWith(stack.lastElementChild)"
    )
    root.evaluate(
        """(root, card) => {
            root.querySelector('#player-card-inventory').insertAdjacentHTML('beforeend', card);
            const guest = root.querySelector('.currentUser-fixture').parentElement.parentElement;
            guest.children[1].children[1].querySelector('span').textContent = '1';
        }""",
        f'<div id="fixture-knight" class="cardContainer-fixture">{icon("card_knight")}</div>',
    )
    knight = root.locator("#fixture-knight")
    available = parse_ledger(root.evaluate(READ_LEDGER))
    assert available.development == (1, 0, 0, 0, 0)
    assert tuple(index for index, _ in available.card_tools) == (0,)
    knight.evaluate("card => card.setAttribute('aria-disabled', 'true')")
    disabled = parse_ledger(root.evaluate(READ_LEDGER))
    assert disabled.development == available.development
    assert disabled.card_tools == ()
    root.evaluate(
        """root => {
            root.querySelector('#fixture-knight').remove();
            const guest = root.querySelector('.currentUser-fixture').parentElement.parentElement;
            guest.children[1].children[1].querySelector('span').textContent = '0';
        }"""
    )
    root.evaluate(
        "(root, markup) => root.insertAdjacentHTML('beforeend', markup)",
        f"""
        <div id="card-panel" style="position:absolute;top:250px;left:100px;background:white">
          <h2>Year of Plenty</h2>
          <div style="display:flex">
            <div class="cardContainer-fixture">{icon("card_wool")}<span>15</span></div>
            <div class="cardContainer-fixture">{icon("card_brick")}<span>0</span></div>
          </div>
          <div class="cardContainer-fixture">{icon("card_wool")}<span>1</span></div>
          <button><img class="iconWrapper-fixture"
              src="https://example.invalid/icon_check.hash.svg"></button>
        </div>
        """,
    )
    card = parse_ledger(root.evaluate(READ_LEDGER)).card_dialog
    assert card.title == "Year of Plenty"
    assert card.picks == (0, 0, 1, 0, 0)
    assert {index for index, _ in card.choices} == {1, 2}
    assert card.confirm is not None
    root.locator("#card-panel > .cardContainer-fixture").evaluate(
        """card => {
            const stack = document.createElement('div');
            stack.className = 'cardStackContainer-fixture';
            stack.style.display = 'flex';
            const second = card.cloneNode(true);
            second.querySelector('span').textContent = '2';
            card.replaceWith(stack);
            stack.append(card, second);
        }"""
    )
    assert parse_ledger(root.evaluate(READ_LEDGER)).card_dialog.picks == (0, 0, 2, 0, 0)
    root.locator("#card-panel").evaluate("panel => panel.remove()")
    root.evaluate(
        """(root, markup) => {
            root.querySelector('.messageContainer-fixture').textContent = 'Select Player to Rob';
            root.insertAdjacentHTML('beforeend', markup);
        }""",
        """
        <div id="robber-panel" style="position:absolute;top:250px;left:100px;background:white">
          <p>Choose a player to steal 1 random card</p>
          <div class="playerOption-fixture selected-fixture">
            <div><div class="blue-fixture"><img alt="bot"></div></div>
            <span>Blue</span>
          </div>
          <div class="playerOption-fixture">
            <div><div class="orange-fixture"><img alt="bot"></div></div>
            <span>Orange</span>
          </div>
          <div class="confirmButton-fixture"><img class="buttonIcon-fixture"
              src="https://example.invalid/icon_check.hash.svg"></div>
        </div>
        """,
    )
    robbery = parse_ledger(root.evaluate(READ_LEDGER)).robbery
    assert [(side, selected) for side, _, selected in robbery.choices] == [
        ("blue", True), ("orange", False)
    ]
    assert robbery.confirm is not None
    root.locator("#robber-panel").evaluate(
        """panel => {
            panel.closest('#ui-game').querySelector('.messageContainer-fixture').textContent = 'Place Settlement';
            panel.remove();
        }"""
    )
    browser_page.locator("#ui-game").evaluate(
        """(root, markup) => root.insertAdjacentHTML('beforeend', markup)""",
        f"""
        <div class="gameTradeOffersWrapper-fixture" style="position:absolute;top:5px;right:5px">
          <div>
            <div class="receivingHalfContainer-fixture">
              <div class="cardContainer-fixture">{icon("card_brick")}<span>2</span></div>
            </div>
            <div class="givingHalfContainer-fixture">
              <div class="red-fixture"><img alt="Player avatar"></div>
              <div class="cardContainer-fixture">{icon("card_wool")}<span>1</span></div>
              <div class="tradeButton-fixture" style="width:24px;height:24px">
                <img class="backgroundImage-fixture" src="https://example.invalid/bg_button_green.hash.svg">
                <img class="iconWrapper-fixture" src="https://example.invalid/icon_check.hash.svg">
              </div>
            </div>
          </div>
        </div>
        """,
    )
    (offer,) = parse_ledger(browser_page.locator("#ui-game").evaluate(READ_LEDGER)).offers
    assert offer.proposer == "red"
    assert offer.give == (0, 0, 1, 0, 0)
    assert offer.receive == (0, 2, 0, 0, 0)
    assert [name for name, _ in offer.willing] == ["green"]

    class NodeTracking:
        _bind_offer_nodes = OfficialSoloTransport._bind_offer_nodes

        def __init__(self):
            self._offer_nodes = []
            self._offer_serial = 0

    tracker = NodeTracking()

    def observed_id():
        snapshot = browser_page.locator("#ui-game").evaluate_handle(READ_LEDGER, True)
        state = snapshot.get_property("state")
        nodes = snapshot.get_property("offerNodes")
        offers = state.json_value()["offers"]
        tracker._bind_offer_nodes(offers, nodes)
        state.dispose()
        nodes.dispose()
        snapshot.dispose()
        return offers[0]["row_id"]

    first_id = observed_id()
    assert observed_id() == first_id
    browser_page.locator(".gameTradeOffersWrapper-fixture > div").evaluate(
        "(node) => { node.replaceWith(node.cloneNode(true)); }"
    )
    assert observed_id() != first_id

    root.evaluate("""root => {
        root.querySelector('.messageContainer-fixture').textContent = 'Game End';
        for (const card of root.querySelectorAll('[class*="avatarAndPoints-"]')) {
            const color = card.querySelector('button span').className.split('-')[0];
            card.insertAdjacentHTML('beforeend', '<span class="username-fixture">' + color + '</span>');
        }
        root.insertAdjacentHTML('beforeend', '<div class="tabContent-fixture">' +
            ['orange', 'green', 'blue', 'red'].map((name, i) => '<div class="row-fixture">' +
                '<button aria-haspopup="dialog" class="playerInfo-fixture">' +
                '<span class="name-fixture">' + name + '</span><img alt="Player avatar"></button>' +
                '<span class="victoryPoint-fixture">' + (i === 0 ? '10' : '2') + '</span></div>'
            ).join('') + '</div>');
    }""")
    terminal = parse_ledger(root.evaluate(READ_LEDGER))
    assert (terminal.winner_color, terminal.winner_score) == ("orange", 10)
    browser_page.locator(".gameTradeOffersWrapper-fixture").evaluate(
        """row => {
            row.querySelector('.receivingHalfContainer-fixture').insertAdjacentHTML(
                'afterbegin', '<span class="blue-fixture"><img alt="bot"></span>');
            row.querySelector('.backgroundImage-fixture').src =
                'https://example.invalid/bg_button_trade.hash.svg';
            row.querySelector('.givingHalfContainer-fixture').insertAdjacentHTML('beforeend',
                '<button class="tradeButton-fixture" aria-label="Create Counter Offer">'
                + '<img class="iconWrapper-fixture" '
                + 'src="https://example.invalid/icon_pencil.hash.svg"></button>');
        }"""
    )
    (incoming,) = parse_ledger(browser_page.locator("#ui-game").evaluate(READ_LEDGER)).offers
    assert (incoming.proposer, incoming.recipient) == ("blue", "red")
    assert (incoming.give, incoming.receive) == (offer.receive, offer.give)
    assert [asset for asset, _ in incoming.replies] == ["icon_check"]
    assert incoming.counter is not None

    browser_page.locator("#ui-game").evaluate(
        """(root, markup) => {
            root.querySelector('.messageContainer-fixture').textContent = 'Select Cards to Discard';
            root.querySelector('#player-card-inventory .cardContainer-fixture span').textContent = '1';
            root.insertAdjacentHTML('beforeend', markup);
        }""",
        f"""
        <div id="discard-fixture" style="position:absolute;top:180px;right:5px">
          <span>Discard Cards (1/1)</span>
          <div class="cardContainer-fixture">{icon("card_lumber")}<span>1</span></div>
          <div class="confirmButton-fixture" style="width:24px;height:24px">
            <img class="buttonIcon-fixture" src="https://example.invalid/icon_check.hash.svg">
          </div>
        </div>
        """,
    )
    discard = parse_ledger(browser_page.locator("#ui-game").evaluate(READ_LEDGER))
    assert discard.hand == (2, 0, 1, 0, 0)
    assert discard.discard.selected == (1, 0, 0, 0, 0)
    assert discard.discard.confirm is not None

    browser_page.locator("#ui-game").evaluate(
        """root => {
            root.querySelector('.messageContainer-fixture').textContent = 'Game End';
            root.querySelector('#discard-fixture').remove();
            const points = root.querySelector('.currentUser-fixture').parentElement
                .querySelector('.victoryPoints-fixture');
            points.textContent = '8 (10)';
            root.insertAdjacentHTML('beforeend', '<h1>Victory!!!</h1>');
        }"""
    )
    terminal = parse_ledger(browser_page.locator("#ui-game").evaluate(READ_LEDGER))
    assert terminal.winner_color == "red"
    assert next(player.points for player in terminal.players if player.guest) == 8


class BrowserGameFixture:
    def __init__(self, *, seed=7, visible_bank=False):
        self.game = FourPlayerGame(max_steps=900)
        self.game.reset(seed)
        self.selection = None
        self.commits = Counter()
        self.last_monopoly = None
        self.visible_bank = visible_bank

    def handle(self, route):
        path = route.request.url.removeprefix(f"{ORIGIN}/")
        if path == route.request.url:
            route.abort()
            return
        raw_seat, *command = urlsplit(path).path.split("/")
        seat = int(raw_seat)
        view = self.game.observe(seat)
        if command:
            operation, version, number = command
            assert int(version) == view.context.version
            action = view.legal_actions[int(number)]
            if operation == "select":
                assert self.selection is None
                self.selection = action
            else:
                assert operation == "commit" and self.selection in (None, action)
                self.game.step(action)
                self.commits[action.kind] += 1
                self.selection = None
                if action.kind == "PLAY_MONOPOLY":
                    self.last_monopoly = (self.game.version, action.resource)
                view = self.game.observe(seat)
        if self.last_monopoly is not None:
            sequence, resource = self.last_monopoly
            # The fixture renders the resource named by the verified declaration.
            view = replace(
                view,
                events=tuple(
                    replace(event, resource=resource)
                    if event.sequence == sequence and event.kind == "PLAY_MONOPOLY"
                    else event
                    for event in view.events
                ),
            )
        if self.visible_bank:
            view = replace(view, bank=tuple(self.game.game.state.resource_freqdeck))
        version = view.context.version
        revision = 2 * version + int(self.selection is not None)
        stages, links = [], []
        for number, action in enumerate(view.legal_actions):
            if self.selection is not None and action != self.selection:
                continue
            step = int(self.selection is not None)
            free_road = view.context.free_roads > 0 and action.kind == "BUILD_ROAD"
            needs_confirmation = action.target is not None and not free_road
            operation = "select" if needs_confirmation and not step else "commit"
            control = UIControl(f"move-{number}", revision, action, "click")
            stages.append({"index": step, "control": asdict(control)})
            label = (
                "Confirm"
                if step
                else (
                    str(action.target)
                    if action.target is not None
                    else action.kind.replace("_", " ").title()
                )
            )
            links.append((control.control_id, f"/{seat}/{operation}/{version}/{number}", label))
        outcome = f"Winner: seat {self.game.winner}" if self.game.winner is not None else "Playing"
        ui = UIState(revision, version, view.context.kind, selected_action=self.selection)
        render_frame(route, view, ui, links, stages=stages, outcome=outcome)


@pytest.mark.parametrize(
    ("seed", "visible_bank"),
    [(7, False), (11, True), (29, False), (43, True), (71, False)],
    ids=("original", "bank-11", "board-29", "bank-43", "board-71"),
)
def test_playwright_browser_game_reaches_verified_terminal_state(browser_page, seed, visible_bank):
    fixture = BrowserGameFixture(seed=seed, visible_bank=visible_bank)
    policies = [HeuristicPolicy(seed + seat) for seat in range(4)]
    browser_page.route("**/*", fixture.handle)
    browser_page.goto(f"{ORIGIN}/0")
    adapter = adapter_for(browser_page)
    for version in range(1, fixture.game.max_steps + 1):
        seat = fixture.game.current_player
        if urlsplit(browser_page.url).path.split("/")[1] != str(seat):
            browser_page.goto(f"{ORIGIN}/{seat}")
        result = adapter.play_action(policies[seat])
        assert result.status == "committed", (result.action, result.reason, browser_page.url)
        assert result.observation.context.version == fixture.game.version == version
        assert not adapter.needs_review
        fixture.game.assert_resource_conservation()
        if fixture.game.winner is not None:
            break
    assert fixture.game.winner in range(4), "recorded game reached its step limit"
    assert browser_page.get_by_text(f"Winner: seat {fixture.game.winner}").is_visible()
    assert fixture.commits["BUILD_SETTLEMENT"] >= 8
    assert fixture.commits["BUILD_ROAD"] >= 8
    assert fixture.commits["ROLL"] and fixture.commits["END_TURN"]
    if seed == 7:
        assert fixture.game.winner == 1
        assert fixture.game.version == 339
        assert set(fixture.commits) == COMMIT_ACTIONS - {
            "DISCARD_BATCH",  # The fixture referee advances one discard at a time.
            "ACCEPT_TRADE",
            "REJECT_TRADE",
            "FINALIZE_TRADE",
        }


@pytest.mark.parametrize("steal", [False, True], ids=("no-victim", "steal"))
def test_playwright_robber_moves_with_verified_victim(browser_page, steal):
    fixture = BrowserGameFixture()
    policies = [HeuristicPolicy(7 + seat) for seat in range(4)]
    view = fixture.game.observe()
    while view.context.kind != "MOVE_ROBBER" or not any(
        (action.partner is not None) == steal for action in view.legal_actions
    ):
        view = fixture.game.step(policies[view.player_id].act(view)).observation
    target = next(
        action
        for action in view.legal_actions
        if action.kind == "MOVE_ROBBER" and (action.partner is not None) == steal
    )

    browser_page.route("**/*", fixture.handle)
    browser_page.goto(f"{ORIGIN}/{view.player_id}")
    result = adapter_for(browser_page).play_action(SimpleNamespace(act=lambda _: target))
    assert result.status == "committed", result.reason
    assert result.observation.robber_tile == target.target
    thefts = [
        event
        for event in result.observation.events
        if event.kind == "STEAL" and event.sequence > view.context.version
    ]
    assert sum(result.observation.hand) == sum(view.hand) + int(steal)
    assert [event.recipient for event in thefts] == ([target.partner] if steal else [])


def ready_development_card(fixture, card):
    policy = HeuristicPolicy(7)
    view = fixture.game.observe()
    while view.context.kind != "PLAY_TURN" or view.context.has_rolled:
        view = fixture.game.step(policy.act(view)).observation
    state = fixture.game.game.state
    state.development_listdeck.remove(card)
    state.player_state[f"P{view.player_id}_{card}_IN_HAND"] += 1
    state.player_state[f"P{view.player_id}_{card}_OWNED_AT_START"] = True
    fixture.game._refresh_actions()
    return fixture.game.observe()


@pytest.mark.parametrize("roads_left", (1, 2))
def test_playwright_road_building_stops_when_piece_supply_runs_out(browser_page, roads_left):
    fixture = BrowserGameFixture()
    view = ready_development_card(fixture, "ROAD_BUILDING")
    fixture.game.game.state.player_state[f"P{view.player_id}_ROADS_AVAILABLE"] = roads_left
    fixture.game._refresh_actions()
    browser_page.route("**/*", fixture.handle)
    browser_page.goto(f"{ORIGIN}/{view.player_id}")
    adapter = adapter_for(browser_page)
    policy = dynamic_v9_player()

    result = adapter.play_action(SelectAction("PLAY_ROAD_BUILDING"))
    assert result.status == "committed", result.reason
    for remaining in reversed(range(roads_left)):
        menu = result.observation.legal_actions
        assert menu and all(action.kind == "BUILD_ROAD" for action in menu)
        result = adapter.play_action(policy)
        assert result.status == "committed", result.reason
        observed = result.observation
        seat = next(player for player in observed.players if player.player_id == view.player_id)
        assert seat.roads_left == remaining
        assert observed.hand == view.hand
    assert len(observed.roads) == len(view.roads) + roads_left
    assert fixture.commits == {"PLAY_ROAD_BUILDING": 1, "BUILD_ROAD": roads_left}
    assert observed.context.free_roads == 0 and observed.context.turn_owner == view.player_id
    assert Action("ROLL") in observed.legal_actions
    fixture.game.assert_resource_conservation()


@pytest.mark.parametrize(
    ("leftover", "picks"),
    [
        pytest.param((0, 0, 0, 0, 0), (), id="empty"),
        pytest.param((0, 0, 0, 0, 1), ("ORE",), id="one-total"),
        pytest.param((0, 0, 0, 0, 2), ("ORE", "ORE"), id="only-duplicate"),
        pytest.param((0, 0, 0, 1, 1), ("WHEAT", "ORE"), id="only-mixed-pair"),
        pytest.param((3, 0, 1, 4, 2), ("WOOD", "ORE"), id="one-empty-pile"),
    ],
)
def test_playwright_year_of_plenty_with_depleted_bank(browser_page, leftover, picks):
    fixture = BrowserGameFixture(visible_bank=True)
    game = fixture.game
    view = ready_development_card(fixture, "YEAR_OF_PLENTY")
    other = (view.player_id + 1) % 4
    state = game.game.state
    before_hands = [game.observe(seat).hand for seat in range(4)]
    for i, resource in enumerate(RESOURCES):
        state.player_state[f"P{other}_{resource}_IN_HAND"] += (
            state.resource_freqdeck[i] - leftover[i]
        )
    state.resource_freqdeck[:] = leftover
    game._record_known_changes(before_hands, "TEST_PUBLIC_GRANT", other)
    game._refresh_actions()
    game.assert_resource_conservation()

    browser_page.route("**/*", fixture.handle)
    browser_page.goto(f"{ORIGIN}/{view.player_id}")
    adapter = adapter_for(browser_page)
    observed = adapter.observe().capture.observation
    assert observed.bank == leftover
    menu = observed.legal_actions
    options = {action for action in menu if action.kind == "PLAY_YEAR_OF_PLENTY"}
    if not picks:
        assert not options and Action("ROLL") in menu
        return
    choice = Action(
        "PLAY_YEAR_OF_PLENTY",
        resource=picks[0],
        second_resource=picks[1] if len(picks) == 2 else None,
    )
    assert choice in options
    pairs = {option for option in options if option.second_resource is not None}
    assert pairs == {
        Action("PLAY_YEAR_OF_PLENTY", resource=first, second_resource=second)
        for first, second in combinations_with_replacement(RESOURCES, 2)
        if all(
            (first, second).count(resource) <= count for resource, count in zip(RESOURCES, leftover)
        )
    }
    for option in options:
        drawn = Counter((option.resource, option.second_resource))
        assert all(drawn[resource] <= count for resource, count in zip(RESOURCES, leftover))

    def choose(observed):
        confirmed = {a for a in observed.legal_actions if a.kind == "PLAY_YEAR_OF_PLENTY"}
        assert confirmed == (pairs if len(picks) == 2 else {choice})
        return choice

    result = adapter.play_action(SimpleNamespace(act=choose))
    assert result.status == "committed", result.reason
    assert result.observation.hand == tuple(
        count + picks.count(resource) for resource, count in zip(RESOURCES, view.hand)
    )
    assert result.observation.development[DEVELOPMENT_CARDS.index("YEAR_OF_PLENTY")] == 0
    assert (
        result.observation.bank
        == tuple(state.resource_freqdeck)
        == tuple(count - picks.count(resource) for resource, count in zip(RESOURCES, leftover))
    )
    assert Action("ROLL") in result.observation.legal_actions
    game.assert_resource_conservation()


class BrowserTradeScenario:
    """One game position with a funded offer and a willing recipient."""

    row_id = "first-visible-offer"

    def __init__(self):
        self.game = FourPlayerGame(max_steps=100)
        view = self.game.reset(7)
        policies = [HeuristicPolicy(7 + seat) for seat in range(4)]
        while not view.context.has_rolled:
            view = self.game.step(policies[view.player_id].act(view)).observation
        assert view.context.kind == "PLAY_TURN" and view.player_id == 0
        self.revision = 0
        self.offer = Action("OFFER_TRADE", give=(0, 0, 1, 0, 0), receive=(0, 0, 0, 1, 0))
        self.market = Market(self.game)
        self.quote = None
        self.recipient_view = None
        self.trade_receipt = None

    def _act(self, operation, seat):
        if operation == "post":
            assert self.quote is None and seat == 0
            self.quote = self.market.post(
                seat, self.game.version, (1, 2), self.offer.give, self.offer.receive
            )
            self.recipient_view = self.market.response_view(self.quote, 1)
        elif operation == "accept":
            assert seat == 1 and self.market.active is self.quote
            reply = Action("ACCEPT_TRADE", offer_id=self.quote.quote_id)
            self.market.respond(self.quote, seat, reply)
        elif operation == "finalize":
            assert seat == 0 and self.market.willing(self.quote) == (1,)
            self.market.select(self.quote, seat, 1)
            # The simulator emits one player-relative delta for each participant.
            # Render a receipt only when both deltas establish the exact exchange.
            events = tuple(e for e in self.game.observe().events if e.sequence == self.game.version)
            assert (
                VisibleEvent(
                    self.game.version,
                    "DOMESTIC_TRADE",
                    1,
                    0,
                    give=self.offer.give,
                    receive=self.offer.receive,
                )
                in events
            )
            assert (
                VisibleEvent(
                    self.game.version,
                    "DOMESTIC_TRADE",
                    1,
                    1,
                    give=self.offer.receive,
                    receive=self.offer.give,
                )
                in events
            )
            self.trade_receipt = VisibleEvent(
                self.game.version,
                "DOMESTIC_TRADE",
                0,
                1,
                give=self.offer.give,
                receive=self.offer.receive,
            )
        else:
            raise AssertionError(f"unrecognized action {operation}")
        self.revision += 1

    def handle(self, route):
        url = urlsplit(route.request.url)
        if f"{url.scheme}://{url.netloc}" != ORIGIN:
            route.abort()
            return
        seat, *command = url.path.strip("/").split("/")
        seat = int(seat)
        if command:
            operation, revision = command
            assert int(revision) == self.revision
            self._act(operation, seat)

        view = self.game.observe(seat)
        action, operation, selected = None, None, None
        rows, links, stages, controls = [], [], [], []
        if self.quote is None:
            action, operation = self.offer, "post"
        elif self.market.active is self.quote:
            willing = self.market.willing(self.quote)
            if seat == 1:
                view = self.recipient_view
                reply = Action("ACCEPT_TRADE", offer_id=self.quote.quote_id)
                selected = reply
                if 1 not in willing:
                    action, operation = reply, "accept"
            elif willing:
                action = Action(
                    "FINALIZE_TRADE",
                    give=self.quote.give,
                    receive=self.quote.receive,
                    offer_id=self.quote.quote_id,
                    partner=willing[0],
                )
                operation = "finalize"
                selected = action
            else:
                view = replace(view, legal_actions=(self.offer,))
            row_controls = ()
            if action is not None:
                control = UIControl(operation, self.revision, action, "click", self.row_id, 1)
                row_controls = (control,)
                if operation == "accept":
                    controls = [control]
                else:
                    stages = [{"index": 0, "control": asdict(control)}]
            rows = [
                UITradeRow(
                    self.row_id,
                    self.quote.quote_id,
                    0,
                    self.quote.give,
                    self.quote.receive,
                    self.revision,
                    tuple(UITradeResponse(partner, "willing") for partner in willing),
                    row_controls,
                )
            ]
        elif self.trade_receipt is not None and seat == 0:
            view = replace(view, events=(*view.events, self.trade_receipt))

        if action is not None:
            view = replace(view, legal_actions=(action,)) if operation != "accept" else view
            links.append((operation, f"/{seat}/{operation}/{self.revision}", operation.title()))
            if operation == "post":
                control = UIControl(operation, self.revision, action, "click")
                stages = [{"index": 0, "control": asdict(control)}]
        ui = UIState(
            self.revision,
            view.context.version,
            view.context.kind,
            selected_action=selected,
            trade_rows=tuple(rows),
        )
        render_frame(
            route,
            view,
            ui,
            links,
            stages=stages,
            controls=controls,
            outcome="Trade settled" if self.trade_receipt is not None else "Trade open",
        )


class SelectAction:
    def __init__(self, kind):
        self.kind = kind

    def act(self, view):
        return next(action for action in view.legal_actions if action.kind == self.kind)


def test_playwright_trade_willingness_precedes_settlement(browser_page):
    scenario = BrowserTradeScenario()
    browser_page.route("**/*", scenario.handle)
    browser_page.goto(f"{ORIGIN}/0")
    adapter = adapter_for(browser_page)
    before = tuple(scenario.game.observe(seat).hand for seat in range(4))
    (posted,) = watch_seat(
        adapter, SelectAction("OFFER_TRADE"), seat=0, max_actions=1, idle_timeout=2
    )
    assert posted.status == "pending", posted.reason
    assert tuple(scenario.game.observe(seat).hand for seat in range(4)) == before

    browser_page.goto(f"{ORIGIN}/1")
    (willing,) = watch_seat(
        adapter, SelectAction("ACCEPT_TRADE"), seat=1, max_actions=2, idle_timeout=1
    )
    assert willing.status == "pending", willing.reason
    assert tuple(scenario.game.observe(seat).hand for seat in range(4)) == before

    browser_page.goto(f"{ORIGIN}/0")
    (settled,) = watch_seat(
        adapter, SelectAction("FINALIZE_TRADE"), seat=0, max_actions=1, idle_timeout=2
    )
    assert settled.status == "committed", settled.reason
    assert browser_page.get_by_text("Trade settled", exact=True).is_visible()
    for seat in range(4):
        direction = {0: 1, 1: -1}.get(seat, 0)
        assert scenario.game.observe(seat).hand == tuple(
            held + direction * (receive - give)
            for held, give, receive in zip(
                before[seat], scenario.offer.give, scenario.offer.receive
            )
        )
    scenario.game.assert_resource_conservation()


def test_playwright_browser_watcher_builds_and_waits_for_its_next_turn(browser_page):
    fixture = BrowserGameFixture()
    browser_page.route("**/*", fixture.handle)
    browser_page.goto(f"{ORIGIN}/0")
    results = list(
        watch_seat(
            adapter_for(browser_page), HeuristicPolicy(7), seat=0, max_actions=3, idle_timeout=2
        )
    )
    assert [result.status for result in results] == ["committed", "committed"]
    assert [result.action.kind for result in results] == ["BUILD_SETTLEMENT", "BUILD_ROAD"]
    assert fixture.game.current_player != 0


def test_trade_row_reads_unnumbered_and_stacked_wildcards(browser_page):
    from catan_bot.adapters.colonist.canvas_counter import WILDCARD_DRAFT_CARD
    from catan_bot.adapters.colonist.canvas_ledger import _composer, _visible_offer
    from catan_bot.adapters.colonist.logs import normalize_snapshot
    from catan_bot.adapters.colonist.trade_terms import trade_posts

    browser_page.route("**/*", lambda route: route.abort())
    browser_page.set_content("""
        <div id="ui-game">
          <div class="avatarAndPoints-fixture">
            <span class="currentUser-fixture"></span>
            <button aria-haspopup="dialog"><span class="red-fixture">
              <img alt="Player avatar" width="20" height="20">
            </span></button>
          </div>
          <div class="gameTradeOffersWrapper-fixture">
            <div>
              <div class="givingHalfContainer-fixture">
                <span class="red-fixture"><img alt="Player avatar" width="20" height="20"></span>
                <div class="cardContainer-fixture">
                  <img alt="Resource Card" width="20" height="20"
                    src="https://example.invalid/card_rescardback.hash.svg">
                </div>
              </div>
              <div class="receivingHalfContainer-fixture">
                <div class="cardContainer-fixture">
                  <img alt="Lumber" width="20" height="20"
                    src="https://example.invalid/card_lumber.hash.svg">1
                </div>
                <div class="leftContainer-fixture">
                  <span class="blue-fixture"><img alt="bot" width="20" height="20"></span>
                </div>
                <div class="rightContainer-fixture">
                  <span class="green-fixture"><img alt="Player avatar" width="20" height="20"></span>
                  <span class="black-fixture"><img alt="Player avatar" width="20" height="20"></span>
                </div>
                <div class="cardStackContainer-fixture">
                  <div class="cardContainer-fixture"><img alt="Any Resource" width="20" height="20">1</div>
                  <div class="cardContainer-fixture"><img alt="Any Resource" width="20" height="20">2</div>
                </div>
              </div>
              <button class="tradeButton-fixture">
                <img class="backgroundImage-fixture" src="https://example.invalid/bg_button_trade.hash.svg"
                  width="20" height="20">
                <img class="buttonIcon-fixture" src="https://example.invalid/icon_check.hash.svg"
                  width="20" height="20">
              </button>
            </div>
          </div>
          <div class="tradeCreatorContainer-fixture">
            <div class="tradeCreatorProposalContainer-fixture">
              <div class="proposalOfferedHalfContainer-fixture"></div>
              <div class="proposalWantedHalfContainer-fixture">
                <div class="cardContainer-fixture" style="width:24px;height:24px">
                  <img alt="Any Resource" width="20" height="20">
                </div>
              </div>
            </div>
          </div>
          <div class="feedMessage-fixture"><span class="messagePart-fixture">Earlier visible event</span></div>
          <div class="feedMessage-fixture">
            <span class="messagePart-fixture">Blue proposed counter offer to Guest, offering </span>
            <span class="messagePart-fixture"><img alt="Resource Card" width="20" height="20"
                  src="https://example.invalid/card_rescardback.hash.svg"></span>
            <span class="messagePart-fixture"> for </span>
            <span class="messagePart-fixture"><img alt="Lumber" width="20" height="20"></span>
          </div>
          <div class="feedMessage-fixture">
            <span class="messagePart-fixture">Blue stole </span>
            <span class="messagePart-fixture"><img alt="Resource Card" width="20" height="20"
                  src="https://example.invalid/card_rescardback.hash.svg"></span>
          </div>
        </div>
    """)
    raw = browser_page.locator("#ui-game").evaluate(READ_LEDGER)
    record, = raw["offers"]
    offer = _visible_offer(record)
    assert (offer.proposer, offer.recipient, offer.give, offer.give_any, offer.receive_any) == (
        "blue", "red", (1, 0, 0, 0, 0), 2, 1,
    )
    assert [asset for asset, _ in offer.replies] == ["icon_check"]
    composer = _composer(raw["composer"])
    assert composer.receive_any == 1
    assert [card for card, _ in composer.receive_draft] == [WILDCARD_DRAFT_CARD]
    before = normalize_snapshot(raw["feed"][:1])
    after = normalize_snapshot(raw["feed"])
    post, = trade_posts(before, after)
    assert (post.proposer, post.recipient, post.give.wildcards, post.receive.wildcards) == (
        "Blue", "Guest", 1, 0,
    )
    assert raw["feed"][-1]["tokens"][-1]["alt"] == "Resource Card"
