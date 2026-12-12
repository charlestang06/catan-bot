"""Four-seat Compact256 value annotations for verified Colonist positions."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from math import fsum, isfinite

from ...contracts import DecisionContext
from .open_seat import OpenSeatBoard, open_seat_state

_SEEDS = (917406, 926579)
_MODEL = "compact256-value-gptq4"


def score_win_odds(view, ask):
    """Score the same public position across two plausible private inventories."""
    board = OpenSeatBoard(view.board)
    owner = view.context.turn_owner
    # The value service reads an ordinary-turn packet. Preserve the board and
    # turn owner without executing a move or advancing any resources.
    context = DecisionContext("PLAY_TURN", owner, owner, view.context.version,
                              turn_number=view.context.turn_number, has_rolled=True)
    position = replace(view, context=context)
    roll = 7
    if view.context.has_rolled:
        for event in reversed(view.events):
            if event.kind == "END_TURN":
                break
            if event.kind == "DICE_ROLL":
                if event.actor == owner and 2 <= event.count <= 12:
                    roll = event.count
                break

    states = []
    for seed in _SEEDS:
        state = open_seat_state(position, board, seed=seed)
        if state not in states:
            states.append(state)
    rows = []
    for state in states:
        reply = ask({
            "op": "trade", "audit": True, "board": board.wire(view.robber_tile),
            "roll": roll, "played_dev": view.context.has_played_development_card,
            "legal": [["end_turn"]], "deals": [], "worlds": [{"state": state, "deals": []}],
        })
        row = reply.get("probabilities")
        if (reply.get("native_rows") != 1 or not isinstance(row, list) or len(row) != 4
                or any(type(p) not in (float, int) or not isfinite(p) or not 0 <= p <= 1 for p in row)
                or abs(fsum(row) - 1) > 1e-5):
            raise ValueError("Invalid four-player probability reply")
        rows.append(row)
    return tuple(fsum(values) / len(rows) for values in zip(*rows, strict=True))


def _key(view):
    return (
        view.buildings, view.roads, view.robber_tile, view.players, view.hand,
        view.development, view.bank, view.development_cards_remaining,
        view.context.turn_owner, view.context.turn_number, view.context.has_rolled,
        view.context.has_played_development_card, view.events[-1:] if view.events else (),
        view.context.actor if view.context.kind == "GAME_END" else None,
    )


class WinOdds:
    """Queue distinct stable positions and publish their scores on the browser thread."""

    def __init__(self, open_scorer, publish, names, record=None):
        self.open_scorer = open_scorer
        self.publish = publish
        self.names = names
        self.record = record
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="colonist-win-odds")
        self.queue = deque()
        self.last_key = None
        self.worker = None
        self.failed = False
        self.terminal = False
        self.previous = None
        self.visible = False

    def _score(self, view):
        if view.context.kind == "GAME_END":
            return tuple(float(seat == view.context.actor) for seat in range(4)), None
        if self.failed or self.open_scorer is None:
            return None, "Compact256 value model unavailable"
        if self.worker is None:
            try:
                self.worker = self.open_scorer()
            except (OSError, RuntimeError, ValueError):
                self.failed = True
                return None, "Compact256 value model unavailable"
        try:
            return score_win_odds(view, self.worker.ask), None
        except (OSError, RuntimeError, EOFError):
            self.failed = True
            return None, "Compact256 value model unavailable"
        except (ValueError, KeyError, TypeError):
            return None, "Current position could not be scored"

    def observe(self, frame):
        view = frame.capture.observation
        if not frame.capture.stable or len(view.players) != 4:
            return
        key = _key(view)
        if key != self.last_key:
            self.last_key = key
            self.queue.append((view.context.version, frame.ui.revision, view.context.turn_number, view.events[-1:],
                               view.context.kind == "GAME_END", self.executor.submit(self._score, view)))
        self._drain()

    def _drain(self):
        latest = None
        names = None
        while self.queue and self.queue[0][-1].done():
            version, revision, turn, events, terminal, future = self.queue.popleft()
            probabilities, reason = future.result()
            if names is None:
                roster = self.names() if callable(self.names) else {}
                names = [roster.get(seat, f"Player {seat + 1}") for seat in range(4)]
            if self.record is not None:
                self.record("win_odds", {
                    "version": version, "revision": revision, "turn": turn,
                    "event_sequence": events[-1].sequence if events else None,
                    "players": names,
                    "model": _MODEL, "probabilities": probabilities, "reason": reason, "terminal": terminal,
                })
            previous = self.previous
            if probabilities is not None:
                self.previous = probabilities
            latest = (probabilities, previous, reason, terminal)
        if latest is not None:
            probabilities, previous, reason, self.terminal = latest
            rows = [] if probabilities is None else [
                {"name": names[seat], "value": probability,
                 "delta": probability - previous[seat] if previous is not None else None}
                for seat, probability in enumerate(probabilities)
            ]
            self.publish(rows, reason, self.terminal, bool(self.queue))
            self.visible = True
        elif self.queue and not self.visible:
            self.publish([], "Scoring position…", False, True)
            self.visible = True

    def close(self):
        self.executor.shutdown(wait=True)
        self._drain()
        if self.worker is not None:
            self.worker.close()
        if not self.terminal and self.visible:
            self.publish(None, None, False, False)


_PANEL = """
    ({url, rows, reason, terminal, pending}) => {
        if (location.href !== url) return;
        let host = document.getElementById('catan-bot-win-odds');
        if (rows === null) {
            host?.remove();
            return;
        }
        if (!host) {
            host = document.createElement('div');
            host.id = 'catan-bot-win-odds';
            host.setAttribute('role', 'region');
            host.setAttribute('aria-label', 'Estimated win chances');
            host.attachShadow({mode: 'open'}).innerHTML = `
                <style>
                    :host { all: initial; position: fixed; right: 12px; top: 52px; z-index: 2147483646;
                        pointer-events: none; width: 190px; padding: 9px 11px; box-sizing: border-box;
                        background: #E8DCC7; color: #343b26; border: 1px solid #8B9D83; border-radius: 16px;
                        font: 12px/1.25 Georgia, serif; }
                    h2 { margin: 0 0 6px; color: #475128; font-size: 14px; }
                    p { margin: 0; }
                    .row + .row { margin-top: 5px; }
                    .line { display: flex; gap: 4px; align-items: baseline; }
                    .name { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
                    .value { font-weight: 700; font-variant-numeric: tabular-nums; }
                    .delta { color: #475128; font-size: 10px; white-space: nowrap; }
                    .track { position: relative; background: #D4B895; height: 5px; margin-top: 2px; border-radius: 16px; }
                    .fill { background: #606C38; height: 100%; border-radius: inherit; }
                    .previous { position: absolute; top: -1px; bottom: -1px; width: 2px;
                        background: #343b26; box-shadow: 0 0 0 1px #E8DCC7; border-radius: 1px; }
                    @media (max-width: 580px) { :host { top: auto; bottom: 10px; width: 170px; } }
                </style>
                <h2></h2><p></p><div id="rows"></div>
            `;
            document.body.append(host);
        }
        const root = host.shadowRoot;
        const text = (tag, value, cls) => {
            const node = document.createElement(tag);
            node.className = cls || '';
            node.textContent = value;
            return node;
        };
        root.querySelector('h2').textContent = terminal ? 'Final result' : 'Est. win chances';
        root.querySelector('p').textContent = reason || (pending ? 'Updating…' : '');
        root.getElementById('rows').replaceChildren(...rows.map(({name, value, delta}) => {
            const percent = Math.round(100 * value);
            const row = text('div', '', 'row');
            const line = text('div', '', 'line');
            line.append(text('span', name, 'name'), text('span', `${percent}%`, 'value'));
            const previous = delta === null ? percent : Math.round(100 * (value - delta));
            if (previous !== percent) {
                const direction = percent > previous ? '↑' : '↓';
                line.append(text('span', `${direction} from ${previous}%`, 'delta'));
            }
            const track = text('div', '', 'track');
            const fill = text('div', '', 'fill');
            fill.style.width = `${percent}%`;
            track.append(fill);
            if (previous !== percent) {
                const marker = text('span', '', 'previous');
                marker.style.left = `clamp(0px, calc(${previous}% - 1px), calc(100% - 2px))`;
                track.append(marker);
            }
            row.append(line, track);
            return row;
        }));
    }
"""


def browser_win_odds(transport):
    from playwright.sync_api import Error

    def publish(rows, reason, terminal, pending):
        try:
            transport.page.evaluate(_PANEL, {"url": transport.match_url, "rows": rows, "reason": reason,
                                            "terminal": terminal, "pending": pending})
        except Error:
            return

    return publish
