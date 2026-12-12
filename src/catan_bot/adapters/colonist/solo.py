"""Launch and bind the browser watcher to an official four-seat bot match."""

from __future__ import annotations

import argparse
import json
import re
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, replace
from importlib import import_module
from math import isfinite
from os import environ
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urljoin, urlsplit

from ..errors import InputNotDispatched, PerceptionError, PerceptionPending
from .archive import MatchArchive
from .attached_board import READ_RENDER_SCENE
from .attached_frames import INPUT_PAUSE_SECONDS, AttachedFrames
from .autoplay import add_policy_options, run_watcher
from .bridge_worker import (
    ATTACH_RETRY_EXIT, DIRECTORY_ENV, ENDPOINT_ENV, QUEUED_EXIT, RELOAD_EXIT, REPEAT_ENV, REQUEUE_RETRY_EXIT,
    RETRY_ENV, WorkerCheckpoint,
)
from .browser import (
    DEFAULT_URL,
    BrowserConnectionError,
    PlaywrightSession,
    PlaywrightTransport,
    _start_playwright,
)
from .canvas_board import read_canvas_position
from .canvas_ledger import READ_LEDGER, parse_ledger
from .handoff import HumanHandoff
from .seat import SEAT_POLICIES, seat_policy_factory
from .staged_execution import StagedCapture
from .turn_preview import browser_panel
from .win_odds import browser_win_odds

_READ_ATTACHED_FRAME = f"""
    root => ({{
        ...({READ_LEDGER})(root, true),
        scene: ({READ_RENDER_SCENE})(),
    }})
"""
_MODE_CARD = '[class*="cardsList-"] > [class*="card-"]:visible'
_SEAT_BUTTON = '#ui-game [class*="avatarAndPoints-"] button[aria-haspopup="dialog"]:visible'
_READ_SEATS = """
    buttons => buttons.map(button => {
        const seat = button.parentElement.parentElement;
        return [
            seat.querySelector('[class*="username-"]')?.innerText.trim() || '',
            Boolean(seat.querySelector('[class*="currentUser-"]')),
        ];
    })
"""
_MANUAL_START_MS = 180_000
_SEARCHING = "Searching for opponents..."


class _AttachmentReload(Exception):
    pass


class _AttachmentPending(Exception):
    pass


def _is_match_url(url):
    parts = urlsplit(url)
    return (
        parts.scheme == "https"
        and parts.netloc == "colonist.io"
        and parts.path == "/"
        and not parts.query
        and bool(parts.fragment)
    )


def _resume_disconnected_match(page, match_url):
    """Use Colonist's visible reconnect link only for the already pinned match."""
    if not _is_match_url(match_url):
        return False
    target = f"{DEFAULT_URL}#reconnectgame={urlsplit(match_url).fragment}"
    if page.url == target:
        return True
    if page.url != DEFAULT_URL:
        return False
    links = [
        link for link in page.get_by_role("link", name="Reconnect", exact=True).all()
        if link.is_visible() and urljoin(DEFAULT_URL, link.get_attribute("href") or "") == target
    ]
    if len(links) != 1:
        return False
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    try:
        links[0].click(timeout=2_000)
    except PlaywrightTimeout:
        return page.url in (target, match_url)
    return True


class OfficialSoloTransport(PlaywrightTransport):
    """Check match identity and the visible roster before each operation."""

    @classmethod
    def launch(cls, transport, *, manual_start=False):
        from playwright.sync_api import TimeoutError as PlaywrightTimeout

        if transport._check() != DEFAULT_URL.rstrip("/") or transport.page.url != DEFAULT_URL:
            raise PerceptionError("start an official bot game from the Colonist home page")
        if manual_start:
            return cls._wait_for_match(transport, manual_start=True)
        page = transport.page
        bots = page.locator("button[aria-pressed]:visible").filter(
            has=page.get_by_role("img", name="Bots", exact=True)
        )
        guest = page.get_by_role("button", name="Continue as Guest", exact=True)
        landing = page.locator("#landingpage_cta_playonline:visible")
        login = page.get_by_role("button", name="Login", exact=True)
        update = page.locator('[role="dialog"]:visible').filter(
            has_text=re.compile(r"\bNew Update v[0-9]+\b")
        )
        membership = page.get_by_role("dialog").filter(
            has=page.get_by_role("heading", name=re.compile(r"^Become a Member!"))
        )

        def dismiss_lobby_notices():
            if update.is_visible():
                controls = update.locator("button:visible")
                if controls.count() != 1:
                    raise PerceptionError("the Colonist update notice has no unique dismiss control")
                controls.click()
                update.wait_for(state="hidden")
            if membership.is_visible():
                close = membership.get_by_role("button", name="Close", exact=True)
                if close.count() != 1:
                    raise PerceptionError("the Colonist membership notice has no unique close control")
                close.click()
                membership.wait_for(state="hidden")

        notices = update.or_(membership)
        bots.or_(guest).or_(landing).or_(notices).first.wait_for(state="visible")
        dismiss_lobby_notices()
        if landing.is_visible():
            landing.click()
            bots.or_(guest).or_(notices).first.wait_for(state="visible")
            dismiss_lobby_notices()
        if not guest.is_visible() and login.is_visible():
            try:
                login.click(timeout=1500)
            except PlaywrightTimeout:
                previous_game = page.locator("#top-notification-container").get_by_text(
                    re.compile(r"^(?:Disconnected from|Playing) 4 player game with id: \S+$")
                )
                if not previous_game.is_visible() or not login.is_enabled():
                    raise
                # The previous game's non-modal banner can cover Login.
                # Use the visible button's normal keyboard activation.
                login.press("Enter")
            guest.wait_for(state="visible")
        if guest.is_visible():
            guest.click()
            bots.or_(notices).first.wait_for(state="visible")
            dismiss_lobby_notices()
        if bots.get_attribute("aria-pressed") != "true":
            bots.click()
        mode = (
            page.locator(_MODE_CARD)
            .filter(has=page.get_by_role("heading", name="4 Player", exact=True))
            .filter(has=page.get_by_role("img", name="bot", exact=True))
        )
        mode.wait_for(state="visible")
        if (
            page.url != DEFAULT_URL
            or bots.get_attribute("aria-pressed") != "true"
        ):
            raise PerceptionError("the official Bots tab is no longer active")
        selected = mode.and_(page.locator('[class^="selected-"], [class*=" selected-"]'))
        if not selected.is_visible():
            mode.get_by_role("heading", name="4 Player", exact=True).click()
            selected.wait_for(state="visible")
        if (
            page.url != DEFAULT_URL
            or bots.get_attribute("aria-pressed") != "true"
            or not selected.is_visible()
        ):
            raise PerceptionError("the official four-player bot mode is no longer selected")
        dismiss_lobby_notices()
        page.get_by_role("button", name="Start Game", exact=True).click()
        return cls._wait_for_match(transport, guest=guest)

    @classmethod
    def _wait_for_match(cls, transport, *, guest=None, manual_start=False):
        from playwright.sync_api import TimeoutError as PlaywrightTimeout

        page = transport.page
        canvas = page.locator("#game-canvas")
        try:
            if manual_start:
                canvas.wait_for(state="visible", timeout=_MANUAL_START_MS)
            else:
                canvas.or_(guest).first.wait_for(state="visible")
            if guest is not None and guest.is_visible():
                guest.click()
                canvas.wait_for(state="visible")
            page.locator(_SEAT_BUTTON).nth(3).wait_for(state="visible")
        except PlaywrightTimeout as error:
            if manual_start:
                message = "no visible four-player bot match appeared before the manual-start deadline"
            else:
                message = "the official Start Game flow did not reach a visible guest bot match"
            raise BrowserConnectionError(message) from error
        return cls(page, timeout_ms=transport.timeout_ms)

    def __init__(self, page, *, timeout_ms):
        super().__init__(page, timeout_ms=timeout_ms)
        super()._check()
        if not _is_match_url(page.url):
            raise PerceptionError("the official lobby did not open a live match")
        self.match_url = page.url
        self.roster = self._roster()
        self._guest_name = None
        self._last_normal_turn_color = None
        self._offer_nodes = []
        self._offer_serial = 0

    def require_first_placement(self):
        deadline = monotonic() + self.timeout_ms / 1000
        while True:
            try:
                ledger = self.read_ledger()
            except PerceptionPending as error:
                if monotonic() >= deadline:
                    raise PerceptionError("the attached opening ledger did not settle") from error
            else:
                guest = next(player for player in ledger.players if player.guest)
                if ledger.prompt == "Place Settlement" and ledger.turn_color == guest.color and not guest.points:
                    return
                waiting_for_opening = not guest.points and (
                    ledger.prompt == "Connected to game"
                    or (
                        ledger.turn_color != guest.color
                        and (
                            ledger.prompt in ("Place Settlement", "Place Road")
                            or ledger.prompt.endswith((" is Placing Settlement", " is Placing Road"))
                        )
                    )
                )
                if not waiting_for_opening or monotonic() >= deadline:
                    raise PerceptionError("attach before making the guest's first settlement placement")
            sleep(0.1)

    def clear_hover(self):
        if self.input_pause is not None:
            self.input_pause()
        self._check()
        self.page.mouse.move(1, 1)
        self._check()

    def _roster(self, *, allow_pending=False):
        rows = self.page.locator(_SEAT_BUTTON).evaluate_all(_READ_SEATS)
        opponents = [name for name, local in rows if not local]
        local_count = len(rows) - len(opponents)
        named = tuple(sorted(name for name in opponents if name))
        valid_shape = (
            local_count <= 1 and len(opponents) <= 3 and len(set(named)) == len(named)
        )
        if valid_shape and len(named) == 3 and local_count == 1:
            return named
        if allow_pending and valid_shape and all(name in self.roster for name in named):
            raise PerceptionPending("the original roster is still rendering")
        raise PerceptionError("the live roster must show three named opponents and the current player")

    def _check(self, *, allow_pending=False):
        origin = super()._check()
        if (
            self.page.url != self.match_url
            or self._roster(allow_pending=allow_pending) != self.roster
            or self.page.url != self.match_url
        ):
            raise PerceptionError("the original official bot match is no longer visible")
        if not self.page.locator("#game-canvas").is_visible():
            if allow_pending:
                raise PerceptionPending("the original match canvas is still rendering")
            raise PerceptionError("the original official bot match is no longer visible")
        return origin

    def read_ledger(self):
        ledger, _ = self._read_frame(include_scene=False)
        return ledger

    def read_attached_frame(self):
        return self._read_frame(include_scene=True)

    def _check_before_input(self):
        from playwright.sync_api import TimeoutError as PlaywrightTimeout

        try:
            return self._check_read()
        except (PerceptionPending, PlaywrightTimeout) as error:
            raise InputNotDispatched("Chrome did not verify the match before input") from error

    def _check_read(self):
        super()._check()
        if self.page.url != self.match_url:
            if _resume_disconnected_match(self.page, self.match_url):
                raise PerceptionPending("reconnecting to the original official match")
            raise PerceptionError("the original official bot match is no longer visible")
        reconnecting = self.page.get_by_text(
            re.compile(r"^reconnecting(?:[, ]+please wait)?[.\s…]*$", re.IGNORECASE)
        )
        if any(message.is_visible() for message in reconnecting.all()):
            raise PerceptionPending("the official match is reconnecting")
        return self._check(allow_pending=True)

    def _read_frame(self, *, include_scene):
        from playwright.sync_api import TimeoutError as PlaywrightTimeout

        try:
            return self._read_frame_once(include_scene=include_scene)
        except PlaywrightTimeout as error:
            raise PerceptionPending("Chrome did not return a current match frame") from error

    def _read_frame_once(self, *, include_scene):
        self._check_read()
        snapshot = self.page.locator("#ui-game").evaluate_handle(
            _READ_ATTACHED_FRAME if include_scene else READ_LEDGER,
            True,
            timeout=self.timeout_ms,
        )
        try:
            state = snapshot.get_property("state")
            nodes = snapshot.get_property("offerNodes")
            try:
                raw = state.json_value()
                self._bind_offer_nodes(raw["offers"], nodes)
            finally:
                state.dispose()
                nodes.dispose()
            scene = None
            if include_scene:
                scene_handle = snapshot.get_property("scene")
                try:
                    scene = scene_handle.json_value()
                finally:
                    scene_handle.dispose()
        finally:
            snapshot.dispose()
        self._check_read()
        try:
            ledger = parse_ledger(raw, previous_turn_color=self._last_normal_turn_color)
        except PerceptionError as error:
            raise PerceptionPending(str(error)) from error
        guest = next(player for player in ledger.players if player.guest)
        roster_name = next(row.get("name") for row in raw["players"] if row["guest"])
        if roster_name:
            if self._guest_name is not None and roster_name != self._guest_name:
                raise PerceptionError("the guest's visible name changed in the attached match")
            self._guest_name = roster_name
        elif guest.name is None and self._guest_name is not None:
            # Cache only the roster label. Feed-only guesses can change as rows scroll.
            ledger = replace(ledger, players=tuple(
                replace(player, name=self._guest_name) if player.guest else player
                for player in ledger.players
            ))
        if ledger.prompt in ("Roll Dice", "Your Turn") or ledger.prompt.endswith((" is rolling dice", "'s Turn")):
            self._last_normal_turn_color = ledger.turn_color
        return ledger, scene

    def _bind_offer_nodes(self, offers, nodes):
        """Assign IDs only while a rendered row survives with the same terms."""
        current = []
        try:
            for index, offer in enumerate(offers):
                handle = nodes.get_property(str(index))
                try:
                    terms = (
                        offer["proposer"],
                        offer.get("recipient"),
                        offer["give"],
                        offer["receive"],
                    )
                    matched = [
                        key
                        for old, stored, key in self._offer_nodes
                        if terms == stored
                        and handle.evaluate("(node, old) => node.isSameNode(old)", old)
                    ]
                    if len(matched) > 1:
                        raise PerceptionError("multiple browser identities for one trade row")
                    if not matched:
                        self._offer_serial += 1
                    key = matched[0] if matched else f"row-{self._offer_serial}"
                    offer["row_id"] = key
                    current.append((handle, terms, key))
                except BaseException:
                    handle.dispose()
                    raise
        except BaseException:
            for handle, _, _ in current:
                handle.dispose()
            raise
        for old, _, _ in self._offer_nodes:
            old.dispose()
        self._offer_nodes = current


def _queue_next_match(transport):
    """Queue from a verified game's result screen in the same browser tab."""
    page = transport.page
    finished_match = transport.match_url
    if page.url != finished_match:
        raise PerceptionError("the completed match tab changed before requeueing")
    play = page.get_by_role("button", name="Play", exact=True)
    offer = page.get_by_text("Explore new worlds", exact=True)
    survey = page.get_by_text("How is your experience?", exact=True)
    searching = page.get_by_text(_SEARCHING, exact=True)
    placement = page.get_by_text(re.compile(r"^Finished \d+/\d+ placement games\.$"))
    started = monotonic()
    deadline = started + 12
    previous = None

    def report(event, **fields):
        print(json.dumps({
            "status": "requeue_trace", "event": event, "elapsed": round(monotonic() - started, 2),
            "match": finished_match, **fields,
        }), flush=True)

    clicked_play = dismissed_offer = dismissed_survey = False
    dismissed_placement = False
    while monotonic() < deadline:
        url = page.url
        if url != finished_match and _is_match_url(url):
            report("next_match_visible", url=url)
            return
        state = (
            url, searching.is_visible(), survey.is_visible(), offer.is_visible(),
            placement.is_visible(), play.count(),
        )
        _, is_searching, has_survey, has_promotion, has_placement, play_buttons = state
        if state != previous:
            report("screen", url=url, searching=is_searching, survey=has_survey,
                   promotion=has_promotion, placement=has_placement, play_buttons=play_buttons)
            previous = state
        if is_searching:
            return
        if not dismissed_survey and has_survey:
            survey_panel = survey.locator(
                "xpath=ancestor::*[.//button[@aria-label='Close' or normalize-space(.)='Close'"
                " or .//img[@alt='Close']]][1]"
            )
            report("click", control="survey_close")
            survey_panel.get_by_role("button", name="Close", exact=True).click(timeout=3_000)
            dismissed_survey = True
        elif not dismissed_placement and url == finished_match and has_placement:
            placement_panel = placement.locator("xpath=ancestor::*[.//button[normalize-space(.)='Continue']][1]")
            report("click", control="placement_continue")
            placement_panel.get_by_role("button", name="Continue", exact=True).click(timeout=3_000)
            dismissed_placement = True
        elif not dismissed_offer and url == finished_match and has_promotion:
            offer_panel = offer.locator(
                "xpath=ancestor::*[.//button[@aria-label='Play' or normalize-space(.)='Play']][1]"
            )
            report("click", control="promotion_play")
            offer_panel.get_by_role("button", name="Play", exact=True).click(timeout=3_000)
            clicked_play = dismissed_offer = True
        elif not clicked_play and url == finished_match and play_buttons == 1:
            report("click", control="scoreboard_play")
            play.click(timeout=3_000)
            clicked_play = True
        else:
            sleep(0.1)
    report("timeout", url=page.url, clicked_play=clicked_play,
           dismissed_promotion=dismissed_offer, dismissed_survey=dismissed_survey,
           dismissed_placement=dismissed_placement)
    raise PerceptionError("Colonist did not show matchmaking after the completed game")



def _resume_matchmaking(transport, checkpoint):
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    try:
        _queue_next_match(transport)
    except (PerceptionError, PlaywrightTimeoutError) as error:
        print(json.dumps({"status": "requeue_pending", "reason": str(error)}), flush=True)
        return REQUEUE_RETRY_EXIT
    checkpoint.queued.touch()
    return QUEUED_EXIT


@contextmanager
def _official_match(args):
    if args.attach is None:
        with PlaywrightSession(
            headed=not args.headless, user_data_dir=args.browser_profile
        ) as session:
            if args.manual_start:
                print(
                    "Start a four-player Bots match as a guest in the opened browser.",
                    flush=True,
                )
            yield OfficialSoloTransport.launch(session.transport, manual_start=args.manual_start)
        return

    port, *urls = args.attach
    match_url = urls[0] if urls else None
    if not port.isascii() or not port.isdecimal() or len(port) > 5 or not 1 <= int(port) <= 65535:
        raise ValueError("attach requires a local Chromium debugging port")
    from_lobby = (
        match_url == DEFAULT_URL
        and (getattr(args, "play", False) or getattr(args, "play_opening", False))
        and not getattr(args, "resume", False)
    )
    if match_url is not None and not from_lobby and not _is_match_url(match_url):
        raise ValueError("attach requires an official Colonist match URL or the lobby for a new game")
    runtime = _start_playwright()
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

        relay = getattr(args, "bridge_endpoint", None)
        checkpoint = getattr(args, "bridge_checkpoint", None)
        completed = (
            checkpoint.completed_match.read_text()
            if checkpoint is not None and checkpoint.completed_match.exists() else None
        )
        queued = completed is not None and checkpoint.queued.exists()
        try:
            browser = runtime.chromium.connect_over_cdp(
                relay or f"http://127.0.0.1:{int(port)}", timeout=10_000
            )
        except PlaywrightError as error:
            if completed is not None:
                raise _AttachmentPending("could not connect the next worker to the Chrome bridge") from error
            if relay:
                raise BrowserConnectionError("could not connect the worker to the Chrome bridge") from error
            raise BrowserConnectionError(
                f"could not attach to Chrome on port {port}; enable remote debugging on that port"
            ) from error
        deadline = monotonic() + (30 if args.play or args.play_opening else 0)
        waiting_for_match = False
        while True:
            if checkpoint is not None and checkpoint.request.exists():
                raise _AttachmentReload
            open_pages = [
                page for context in browser.contexts for page in context.pages if not page.is_closed()
            ]
            pages = [
                page for page in open_pages
                if (page.url == match_url if match_url is not None else _is_match_url(page.url))
                and (not queued or page.url != completed)
            ]
            if len(pages) > 1 or (pages and (from_lobby or (match_url and args.capture))):
                break
            if pages and pages[0].locator("#game-canvas").is_visible():
                break
            if checkpoint is not None and match_url is not None and not pages:
                if any(_resume_disconnected_match(page, match_url) for page in open_pages):
                    if monotonic() >= deadline:
                        raise PerceptionError("the original Colonist match did not reconnect")
                    sleep(0.25)
                    continue
            lobby = next((page for page in open_pages if page.url == DEFAULT_URL), None)
            searching = queued and not pages and any(
                page.url == completed and page.get_by_text(_SEARCHING, exact=True).is_visible()
                for page in open_pages
            )
            if checkpoint is not None and match_url is None and not pages and (lobby is not None or searching):
                if not waiting_for_match:
                    print(json.dumps({"status": "waiting_for_match"}), flush=True)
                    waiting_for_match = True
                deadline = monotonic() + 30
                if lobby is None:
                    sleep(0.25)
                else:
                    try:
                        lobby.wait_for_url(_is_match_url, timeout=250, wait_until="commit")
                    except PlaywrightTimeoutError:
                        pass
                continue
            if monotonic() >= deadline:
                if completed is not None and len(pages) <= 1:
                    raise _AttachmentPending("the next Colonist board is not ready")
                if pages and (args.play or args.play_opening):
                    raise PerceptionError("the Colonist game board did not finish loading")
                break
            sleep(0.25)
        if match_url is None:
            if len(pages) != 1:
                raise PerceptionError(
                    "automatic attachment requires exactly one visible Colonist game tab; "
                    "use --attach PORT MATCH_URL to select a specific tab"
                )
            match_url = pages[0].url
        if len(pages) != 1:
            raise PerceptionError("attach requires exactly one open tab with that official URL")
        try:
            if from_lobby:
                transport = OfficialSoloTransport.launch(PlaywrightTransport(pages[0], timeout_ms=30_000))
            else:
                transport = OfficialSoloTransport(pages[0], timeout_ms=10_000)
                if transport.match_url != match_url:
                    raise PerceptionError("the selected match tab navigated before attachment")
            transport._check()
        except (BrowserConnectionError, PerceptionError) as error:
            # This is still attachment. No gameplay input has been attempted.
            if completed is not None:
                raise _AttachmentPending(str(error)) from error
            raise
        if not args.capture and not getattr(args, "resume", False):
            transport.require_first_placement()
        yield transport
    finally:
        # Release our debugging connection. The browser and its pages are user-owned.
        runtime.stop()


class _ScreenReader:
    def __init__(self, reader):
        if not callable(getattr(reader, "read", None)):
            raise TypeError("reader factory must return a screenshot reader")
        self.reader = reader

    def read(self, screenshot):
        frame = self.reader.read(screenshot)
        if type(frame) is not StagedCapture or frame.capture.screenshot_sha256 is None:
            raise PerceptionError("the official reader must bind evidence to the live screenshot")
        return frame


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--capture", metavar="PNG", help="save one rendered frame")
    mode.add_argument(
        "--play-opening", action="store_true", help="play the four guest opening placements"
    )
    mode.add_argument("--play", action="store_true", help="play using the built-in canvas reader")
    mode.add_argument(
        "--reader-factory", help="importable module:callable returning a screen reader"
    )
    parser.add_argument("--seat", type=int, default=0, help="guest ID in the reader's observations")
    parser.add_argument(
        "--resume", action="store_true",
        help="resume a settled position in the attached bot match",
    )
    parser.add_argument(
        "--inspect-board", action="store_true", help="decode the public board in a capture"
    )
    parser.add_argument(
        "--manual-start", action="store_true", help="wait for a bot match you start in the browser"
    )
    parser.add_argument(
        "--browser-profile",
        metavar="DIRECTORY",
        help="reuse a dedicated Playwright profile for this bot watcher",
    )
    parser.add_argument(
        "--attach",
        nargs="+",
        metavar="PORT [MATCH_URL]",
        help="use an existing Chrome debugging port and optionally select a specific tab",
    )
    add_policy_options(parser, policies=(*SEAT_POLICIES, "v13", "v13.1"))
    parser.add_argument("--trade-audit", action="store_true", help="emit newly observed guest trade receipts")
    parser.add_argument("--replay-dir", type=Path, default=Path("runs/colonist-replays"),
                        help="local directory for durable attached-game replays")
    parser.add_argument("--no-replay", action="store_true", help="disable attached-game replay archives")
    parser.add_argument(
        "--decision-audit", action=argparse.BooleanOptionalAction,
        help="emit adapter menus, policy choices, and V13 requests as JSON (on by default during play)",
    )
    handoff = parser.add_mutually_exclusive_group()
    handoff.add_argument(
        "--handoff-after", type=float, metavar="SECONDS",
        help="pause attached play for human control when action verification stalls (V13 default: 12 seconds)",
    )
    handoff.add_argument("--no-handoff", action="store_true", help="run without the takeover panel")
    parser.add_argument("--no-next-turn-preview", action="store_true", help="hide the V13 next-turn panel")
    parser.add_argument(
        "--action-pause", type=float, metavar="SECONDS",
        help="override regular attached state-read pacing (default: 75–150 ms)",
    )
    parser.set_defaults(actions=None, idle_timeout=None)
    args = parser.parse_args(argv)
    args.bridge_endpoint = environ.get(ENDPOINT_ENV)
    checkpoint = None
    if args.bridge_endpoint:
        endpoint = urlsplit(args.bridge_endpoint)
        if not (
            endpoint.scheme == "ws" and endpoint.hostname == "127.0.0.1"
            and endpoint.port and endpoint.username is None
            and endpoint.path.startswith("/worker/") and not (endpoint.query or endpoint.fragment)
            and DIRECTORY_ENV in environ
        ):
            parser.error("invalid local Chrome bridge configuration")
        if not args.play or args.attach is not None:
            parser.error("the Chrome bridge runs --play and selects its own attachment")
        checkpoint = WorkerCheckpoint(Path(environ[DIRECTORY_ENV]))
        args.bridge_checkpoint = checkpoint
        args.attach = [str(endpoint.port)]
        if checkpoint.match.exists() and not checkpoint.completed_match.exists():
            args.attach.append(checkpoint.match.read_text().strip())
        args.resume = True
    if args.attach is not None and len(args.attach) > 2:
        parser.error("--attach accepts a port and an optional match URL")
    if args.attach is None and (args.play or args.play_opening):
        args.attach = [environ.get("CATAN_BOT_CHROME_PORT", "9222")]
    if args.play and args.attach and len(args.attach) == 1:
        args.resume = True
    if args.policy in ("v13", "v13.1") and not (args.play or args.play_opening):
        parser.error("V13 requires attached --play or --play-opening")
    if args.trade_audit and not args.play:
        parser.error("--trade-audit requires attached --play")
    if args.decision_audit is None:
        args.decision_audit = args.play or args.play_opening
    elif args.decision_audit and not (args.play or args.play_opening):
        parser.error("--decision-audit requires attached --play or --play-opening")
    if args.play and args.policy in ("v13", "v13.1") and args.handoff_after is None and not args.no_handoff:
        args.handoff_after = 12.0
    if args.handoff_after is not None:
        if not isfinite(args.handoff_after) or args.handoff_after <= 0:
            parser.error("--handoff-after must be finite and positive")
        if not args.play or args.attach is None or args.reader_factory:
            parser.error("--handoff-after requires attached --play")
    if args.action_pause is not None:
        if not isfinite(args.action_pause) or args.action_pause < 0:
            parser.error("--action-pause must be a finite, nonnegative number")
        if not (args.play or args.play_opening):
            parser.error("--action-pause requires attached --play or --play-opening")
    if args.inspect_board and not args.capture:
        parser.error("--inspect-board requires --capture")
    if args.resume and not args.play:
        parser.error("--resume requires --play with --attach")
    if args.manual_start and args.headless:
        parser.error("--manual-start requires a visible browser")
    if args.attach and (args.manual_start or args.browser_profile is not None or args.headless):
        parser.error("--attach uses an existing browser and cannot use launch options")
    if args.actions is None:
        args.actions = 1000 if args.play else 100
    if args.idle_timeout is None and not (args.play or args.play_opening):
        args.idle_timeout = 15.0
    try:
        reader = None
        if args.reader_factory:
            module, sep, name = args.reader_factory.partition(":")
            if not sep or not module or not name:
                raise ValueError("reader factory must be an importable module:callable")
            factory = getattr(import_module(module), name, None)
            if not callable(factory):
                raise ValueError("reader factory is not callable")
            reader = _ScreenReader(factory())
        with ExitStack() as session:
            raw_policy = None
            if args.policy in ("v13", "v13.1"):
                create = session.enter_context(seat_policy_factory(args.policy, args.model_factory))
                raw_policy = create(args.seat)
                raw_policy.warm_workers()
            transport = session.enter_context(_official_match(args))
            repeat = checkpoint is not None and environ.get(REPEAT_ENV) == "1"
            if repeat and checkpoint.completed_match.exists():
                if checkpoint.completed_match.read_text() == transport.match_url:
                    return _resume_matchmaking(transport, checkpoint)
            if checkpoint is not None:
                checkpoint.write(checkpoint.match, transport.match_url)
                if repeat:
                    checkpoint.queued.unlink(missing_ok=True)
                    checkpoint.completed_match.unlink(missing_ok=True)
            if reader is not None:
                return run_watcher(args, transport, reader)
            if args.play_opening or args.play:
                if args.play_opening:
                    args.actions = min(args.actions, 4)
                action_pause = args.action_pause
                transport.input_pause = lambda: sleep(INPUT_PAUSE_SECONDS)
                reader = AttachedFrames(transport, args.seat, normal=args.play, action_pause=action_pause)
                if args.trade_audit:
                    def report_trade(event):
                        if args.seat in (event.actor, event.recipient):
                            print(json.dumps({"status": "trade_receipt", **asdict(event)}), flush=True)

                    reader.receipts.on_trade = report_trade
                if checkpoint is not None:
                    def prepare_policy(policy):
                        return reader.resume_policy(policy, clear_expired_draft=True)
                else:
                    prepare_policy = reader.resume_policy if args.resume else reader.with_policy
                archive = None
                try:
                    if not args.no_replay:
                        archive = MatchArchive(
                            args.replay_dir, transport.match_url, seat=args.seat, policy=args.policy,
                            checkpoint=checkpoint.archive if checkpoint is not None else None,
                        )
                        reader.replay_archive = archive
                        print(json.dumps({"status": "replay_recording", "path": str(archive.path)}), flush=True)
                    result = run_watcher(
                        args,
                        reader,
                        reader,
                        require_all=True,
                        persistent_actions=True,
                        human_handoff=HumanHandoff(reader, after=args.handoff_after)
                        if args.handoff_after is not None else None,
                        after_action=reader.after_action if args.play or action_pause != 0 else None,
                        prepare_policy=prepare_policy if args.play else None,
                        on_idle=reader.expire_quote if args.play else None,
                        terminal_winner=(lambda: reader.winner) if args.play else None,
                        terminal_score=(lambda: reader.winner_score) if args.play else None,
                        stop_at_checkpoint=(lambda: checkpoint.request.exists() and reader.can_reload())
                        if checkpoint is not None else None,
                        report_waits=checkpoint is not None,
                        replay_archive=archive,
                        resume_advanced_turn=(
                            reader.resume_advanced_turn if args.no_handoff else reader.resume_expired_input
                        ) if checkpoint is not None else None,
                        publish_preview=browser_panel(transport)
                        if args.play and args.policy in ("v13", "v13.1") and not args.no_next_turn_preview else None,
                        publish_odds=browser_win_odds(transport)
                        if args.play and args.policy in ("v13", "v13.1") else None,
                        raw_policy=raw_policy,
                        retry_blocked_input=checkpoint is not None and environ.get(RETRY_ENV) == "1",
                    )
                    if checkpoint is not None and result == 0 and reader.winner is not None:
                        if repeat:
                            if archive is not None and (packed := archive.path.with_suffix(".jsonl.gz")).is_file():
                                checkpoint.write(checkpoint.review, str(packed.resolve()))
                            checkpoint.write(checkpoint.completed_match, transport.match_url)
                        checkpoint.match.unlink(missing_ok=True)
                        checkpoint.archive.unlink(missing_ok=True)
                        if repeat:
                            if not checkpoint.request.exists():
                                return _resume_matchmaking(transport, checkpoint)
                            return RELOAD_EXIT
                    return result
                finally:
                    if archive is not None:
                        archive.close()
                    reader.close()
            ledger = transport.read_ledger() if args.inspect_board else None
            capture = transport.capture(args.capture)
            result = {
                "screenshot": str(capture.image_path),
                "metadata": str(capture.metadata_path),
            }
            if ledger is not None:
                if transport.read_ledger() != ledger:
                    raise PerceptionError("the visible player ledger changed during the capture")
                result["ledger"] = asdict(ledger)
                result["position"] = asdict(read_canvas_position(capture.image_path.read_bytes()))
            print(json.dumps(result))
    except _AttachmentReload:
        return RELOAD_EXIT
    except _AttachmentPending as error:
        print(json.dumps({"status": "attachment_pending", "reason": str(error)}), flush=True)
        return ATTACH_RETRY_EXIT
    except (ImportError, OSError, RuntimeError, TypeError, ValueError) as error:
        parser.error(str(error))
    return 0
