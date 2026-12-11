"""Show a private Compact256 preview on the verified Colonist match tab."""

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from ...consequences import PUBLIC_BUILD_COSTS
from ...contracts import Action, DecisionContext, Road
from ...settlement_sites import connected_settlement_sites
from .canvas_turn import main_purchase_menu, purchase_targets
from .handoff import _bundle, _location

_LOG = logging.getLogger(__name__)

_PANEL = """
    ({url, move, detail}) => {
        if (location.href !== url) return;
        const id = 'catan-bot-next-turn';
        let panel = document.getElementById(id);
        if (!move) {
            panel?.remove();
            return;
        }
        if (!panel) {
            panel = document.createElement('div');
            panel.id = id;
            panel.setAttribute('role', 'region');
            panel.setAttribute('aria-label', 'Next turn');
            const root = panel.attachShadow({mode: 'open'});
            root.innerHTML = `
                <style>
                    :host { all: initial; position: fixed; top: 52px; left: 12px; z-index: 2147483646;
                        pointer-events: none; box-sizing: border-box; width: min(282px, calc(100vw - 24px));
                        padding: 10px 13px; border: 1px solid #8B9D83; border-radius: 16px;
                        background: #E8DCC7; color: #343b26; font: 14px/1.35 Georgia, serif; }
                    h2 { margin: 0; font: 700 15px Georgia, serif; color: #475128; }
                    p { margin: 5px 0 0; }
                    small { display: block; margin-top: 5px; color: #52573f; font-size: 12px; }
                </style>
                <h2>Next turn</h2>
                <p id="move"></p><p id="detail"></p>
                <small>Compact256 previews builds and bank trades if your hand stays the same after the roll.</small>
            `;
            document.body.append(panel);
        }
        panel.shadowRoot.getElementById('move').textContent = move;
        const context = panel.shadowRoot.getElementById('detail');
        context.hidden = !detail;
        context.textContent = detail || '';
    }
"""

_BUILD_NAMES = {
    "BUILD_SETTLEMENT": "a settlement",
    "BUILD_CITY": "a city",
    "BUILD_ROAD": "a road",
    "BUY_DEVELOPMENT_CARD": "a development card",
}


def projected_turn(view):
    if (
        view.context.kind != "PLAY_TURN"
        or view.context.offer is not None
        or view.bank is None
        or view.development_cards_remaining is None
        or (view.context.turn_owner == view.player_id and view.context.has_rolled)
    ):
        return None
    # Strip capture revisions and live controls from the hypothetical decision.
    context = DecisionContext("PLAY_TURN", view.player_id, view.player_id, 0,
                              turn_number=view.context.turn_number, has_rolled=True)
    return replace(view, context=context, legal_actions=main_purchase_menu(view))


def _shortfall(hand, kind):
    return tuple(max(0, cost - held) for held, cost in zip(hand, PUBLIC_BUILD_COSTS[kind], strict=True))


def _purchase_status(view, after_trade=None):
    targets = purchase_targets(view)
    targets["BUY_DEVELOPMENT_CARD"] = view.development_cards_remaining
    shortfalls = [(kind, _shortfall(view.hand, kind)) for kind in _BUILD_NAMES if targets[kind]]
    shortfalls = [(kind, missing) for kind, missing in shortfalls if any(missing)]
    if after_trade is not None:
        return next((f"That would make {_BUILD_NAMES[kind]} affordable."
                     for kind, _ in shortfalls if not any(_shortfall(after_trade, kind))), None)
    if shortfalls:
        kind, missing = min(shortfalls, key=lambda choice: sum(choice[1]))
        return f"You’re {_bundle(missing)} short of {_BUILD_NAMES[kind]}."
    return None


def describe_preview(view, action):
    kind = action.kind
    if kind == "END_TURN":
        return "I’d hold these cards.", _purchase_status(view)
    if kind == "MARITIME_TRADE":
        after = tuple(h - give + get for h, give, get in zip(view.hand, action.give, action.receive, strict=True))
        return f"I’d trade {_bundle(action.give)} for {_bundle(action.receive)} at the bank.", _purchase_status(view, after)
    if kind == "BUY_DEVELOPMENT_CARD":
        return "I’d buy a development card.", None
    verb = "upgrade to" if kind == "BUILD_CITY" else "build"
    move = f"I’d {verb} {_BUILD_NAMES[kind]} {_location(action, view)}."
    if kind != "BUILD_ROAD" or not any(p.settlements_left for p in view.players if p.player_id == view.player_id):
        return move, None
    before = connected_settlement_sites(view.board, view.buildings, view.roads, view.player_id)
    roads = (*view.roads, Road(action.target, view.player_id))
    opened = connected_settlement_sites(view.board, view.buildings, roads, view.player_id)
    site = next((site for site in opened if site not in before), None)
    if site is None:
        return move, None
    detail = f"That road opens a settlement spot {_location(Action('BUILD_SETTLEMENT', target=site), view)}."
    hand = tuple(h - cost for h, cost in zip(view.hand, PUBLIC_BUILD_COSTS[kind], strict=True))
    missing = _shortfall(hand, "BUILD_SETTLEMENT")
    if any(missing):
        detail += f" You’d still need {_bundle(missing)} to settle there."
    return move, detail


class TurnPreview:
    """Keep a single background search and publish only a matching public position."""

    def __init__(self, prepare_search, publish):
        self.prepare_search = prepare_search
        self.publish = publish
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="colonist-next-turn")
        self.pending = None
        self.requested = None
        self.result = None
        self.message = None

    def _show(self, move=None, detail=None):
        message = (move, detail)
        if message != self.message:
            self.publish(*message)
            self.message = message

    def observe(self, view):
        projected = projected_turn(view) if view is not None else None
        if projected is None:
            self._show()
            return
        # Events include capture revisions. The search inputs that can change
        # during a turn are the board position, public player counters and stock.
        key = (projected.board, projected.buildings, projected.roads, projected.robber_tile,
               projected.players, projected.hand, projected.development, projected.bank,
               projected.development_cards_remaining)
        if len(projected.legal_actions) == 1:
            self._show(*describe_preview(projected, projected.legal_actions[0]))
            return
        if self.pending is not None and self.pending.done():
            error = self.pending.exception()
            if error is not None:
                _LOG.debug("Compact256 turn preview failed", exc_info=error)
            action = self.pending.result() if error is None else None
            self.result = (self.requested, action)
            self.pending = None
        if self.result is not None and self.result[0] == key:
            action = self.result[1]
            if action in projected.legal_actions:
                self._show(*describe_preview(projected, action))
            else:
                self._show("Preview unavailable for this position.")
            return
        if self.pending is None:
            self.requested = key
            self.pending = self.executor.submit(self.prepare_search(projected))
        self._show("Looking at your current hand…")

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)
        self._show()


def browser_panel(transport):
    from playwright.sync_api import Error

    def publish(move, detail):
        try:
            transport.page.evaluate(_PANEL, {"url": transport.match_url, "move": move, "detail": detail})
        except Error:
            # A detached/reloading tab should not interrupt live play.
            return

    return publish
