"""Drive an independent simulator through real browser inputs on a local fixture."""

import html
import json
import os
from collections import Counter
from dataclasses import asdict, replace
from urllib.parse import urlsplit

import pytest

from catan_bot.adapters.calibration import ScreenCalibration
from catan_bot.adapters.colonist.browser import PlaywrightTransport
from catan_bot.adapters.colonist.rendered import RenderedFixtureReader
from catan_bot.adapters.colonist.staged_execution import StagedBrowserAdapter
from catan_bot.adapters.colonist.transitions import COMMIT_ACTIONS
from catan_bot.adapters.colonist.ui import UIControl, UIState
from catan_bot.adapters.observation_io import observation_to_dict
from catan_bot.opponents import HeuristicPolicy
from catan_bot.simulator import FourPlayerGame

ORIGIN = "http://127.0.0.1:8765"


class BrowserGameFixture:
    def __init__(self):
        self.game = FourPlayerGame(max_steps=900)
        self.game.reset(7)
        self.selection = None
        self.commits = Counter()
        self.last_monopoly = None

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
        version = view.context.version
        revision = 2 * version + int(self.selection is not None)
        stages, links = [], []
        for number, action in enumerate(view.legal_actions):
            if self.selection is not None and action != self.selection:
                continue
            step = int(self.selection is not None)
            target = action.target is not None
            operation = "select" if target and not step else "commit"
            control = UIControl(f"move-{number}", revision, action, "click")
            stages.append({"index": step, "control": asdict(control)})
            label = (
                "Confirm"
                if step
                else (str(action.target) if target else action.kind.replace("_", " ").title())
            )
            links.append(
                f'<a data-browser-control="{control.control_id}" '
                f'href="/{seat}/{operation}/{version}/{number}">{html.escape(label)}</a>'
            )
        frame = {
            "format": "colonist-rl.rendered-browser-frame",
            "version": 1,
            "observation": observation_to_dict(view),
            "ui": asdict(
                UIState(revision, version, view.context.kind, selected_action=self.selection)
            ),
            "stages": stages,
        }
        outcome = f"Winner: seat {self.game.winner}" if self.game.winner is not None else "Playing"
        route.fulfill(
            content_type="text/html",
            body=f"""<!doctype html><meta charset="utf-8"><title>Browser game fixture</title>
            <link rel="icon" href="data:,">
            <style>
                body {{ font: 14px system-ui; }}
                nav {{ display: grid; grid-template-columns: repeat(9, 1fr); gap: 4px; }}
                a {{ text-align: center; background: #ddd; padding: 3px; color: #222; }}
                pre {{ height: 48px; overflow: auto; }}
            </style><p>{outcome}</p><nav>{"".join(links)}</nav>
            <pre id="browser-observation">{html.escape(json.dumps(frame))}</pre>""",
        )


@pytest.mark.skipif(
    os.environ.get("CATAN_BOT_BROWSER_GAME", os.environ.get("COLONIST_RL_BROWSER_GAME")) != "1",
    reason="opt-in full local browser game",
)
def test_playwright_browser_game_reaches_verified_terminal_state():
    playwright = pytest.importorskip("playwright.sync_api")
    fixture = BrowserGameFixture()
    policies = [HeuristicPolicy(7 + seat) for seat in range(4)]
    with playwright.sync_playwright() as runtime:
        channel = os.environ.get("CATAN_BOT_BROWSER_CHANNEL", os.environ.get("COLONIST_RL_BROWSER_CHANNEL"))
        with runtime.chromium.launch(headless=True, channel=channel) as browser:
            page = browser.new_page(viewport={"width": 920, "height": 480})
            page.route("**/*", fixture.handle)
            page.goto(f"{ORIGIN}/0")
            transport = PlaywrightTransport(page)
            adapter = StagedBrowserAdapter(
                transport=transport,
                reader=RenderedFixtureReader(transport),
                calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
                authorized=True,
                enabled=True,
                poll_interval=0,
            )
            while fixture.game.winner is None:
                seat = fixture.game.current_player
                if urlsplit(page.url).path.split("/")[1] != str(seat):
                    page.goto(f"{ORIGIN}/{seat}")
                result = adapter.play_action(policies[seat])
                assert result.status == "committed", (result.action, result.reason, page.url)
                assert result.observation.context.version == fixture.game.version
            assert page.get_by_text(f"Winner: seat {fixture.game.winner}").is_visible()
            assert fixture.game.winner == 1
            assert fixture.game.version == 339
            assert set(fixture.commits) == COMMIT_ACTIONS - {
                "ACCEPT_TRADE",
                "REJECT_TRADE",
                "FINALIZE_TRADE",
            }
