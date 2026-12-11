"""Show a private Compact256 preview on the verified Colonist match tab."""

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from ...contracts import Action, DecisionContext
from ...planner.strategy_preview import HORIZON, forecast_strategy
from ...planner.v9_planning import AWARD, CITY, plan_cost, strategic_goals
from .canvas_turn import main_purchase_menu
from .handoff import _bundle, _location

_LOG = logging.getLogger(__name__)

_PANEL = """
    ({url, goal, detail, move}) => {
        if (location.href !== url) return;
        const id = 'catan-bot-next-turn';
        let panel = document.getElementById(id);
        if (!goal && !move) {
            panel?.remove();
            return;
        }
        if (!panel) {
            panel = document.createElement('div');
            panel.id = id;
            panel.setAttribute('role', 'region');
            panel.setAttribute('aria-label', 'Next turn strategy');
            const root = panel.attachShadow({mode: 'open'});
            root.innerHTML = `
                <style>
                    :host { all: initial; position: fixed; top: 52px; left: 12px; z-index: 2147483646;
                        pointer-events: none; box-sizing: border-box; width: min(282px, calc(100vw - 24px));
                        padding: 10px 13px; border: 1px solid #8B9D83; border-radius: 16px;
                        background: #E8DCC7; color: #343b26; font: 14px/1.35 Georgia, serif; }
                    h2 { margin: 0; font: 700 15px Georgia, serif; color: #475128; }
                    p { margin: 5px 0 0; }
                    #detail { white-space: pre-line; font-size: 13px; }
                    small { display: block; margin-top: 5px; color: #52573f; font-size: 12px; }
                </style>
                <h2>Next turn</h2>
                <p id="goal"></p><p id="detail"></p>
                <small id="move"></small>
            `;
            document.body.append(panel);
        }
        for (const [id, text] of Object.entries({goal, detail, move})) {
            const line = panel.shadowRoot.getElementById(id);
            line.hidden = !text;
            line.textContent = text || '';
        }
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


def _shortfall(hand, cost):
    return tuple(max(0, needed - held) for held, needed in zip(hand, cost, strict=True))


def select_goal(view, previous=None):
    viable = [quote for quote in strategic_goals(view) if quote.reached > 0]
    best = max(viable, key=lambda quote: quote.value, default=None)
    if best is None or previous is None:
        return best
    incumbent = max(
        (quote for quote in viable if (quote.plan.kind, quote.plan.target) == (previous.kind, previous.target)),
        key=lambda quote: quote.value,
        default=None,
    )
    # Keep the same destination when funding or route changes leave the scores close.
    return incumbent if incumbent is not None and incumbent.value >= 0.90 * best.value else best


def _goal_title(view, plan):
    if plan.kind == AWARD:
        return f"Race for Longest Road with a trail of {plan.award_length} roads."
    location = _location(Action(plan.kind, target=plan.target), view)
    if plan.kind == CITY:
        return f"Upgrade the settlement {location}."
    return f"Settle {location}."


def describe_goal(view, quote, *, forecast=None):
    plan = quote.plan
    goal = _goal_title(view, plan)
    benefit = None
    if plan.kind == CITY:
        benefit = "Double production at that site."
    elif plan.kind != AWARD:
        port = next((port for port in view.board.ports if plan.target in port.vertices), None)
        if port is None:
            benefit = "Add another point and more production."
        elif port.resource is None:
            benefit = "Gain a 3:1 port."
        else:
            benefit = f"Gain a 2:1 {port.resource.lower()} port."
    detail = []
    if plan.roads and (forecast is None or not forecast.steps):
        roads = f"{plan.roads} road" + ("s" if plan.roads != 1 else "")
        location = _location(Action("BUILD_ROAD", target=plan.first_edge), view)
        detail.append(f"{roads.capitalize()} to go, starting {location}.")
    if benefit:
        detail.append(benefit)
    missing = _shortfall(view.hand, plan_cost(plan))
    if any(missing):
        detail.append(f"Still need {_bundle(missing)} for the full goal.")
    else:
        detail.append("Your hand covers the full cost.")
    lines = [" ".join(detail)]
    if forecast is not None and forecast.steps:
        for index, (step, funding) in enumerate(zip(forecast.steps, forecast.funding, strict=True), start=1):
            if step.kind == "BUILD_ROAD":
                label = f"Road {_location(step, view)}"
            else:
                label = "Settle the site" if step.kind == "BUILD_SETTLEMENT" else "Upgrade to a city"
            lines.append(f"{index}. {label} · {_funding_label(funding)}")
        if forecast.follow_up is not None:
            following = _goal_title(view, forecast.follow_up)
            if forecast.follow_up.roads:
                count = forecast.follow_up.roads
                following = f"{following[:-1]} via {count} more " + ("road." if count == 1 else "roads.")
            lines.append(f"Then {following[0].lower()}{following[1:]} Both goals: {_funding_label(forecast.both)}.")
        lines.append("Dice-only funding estimate. Trades and rival moves can change the plan.")
    return goal, "\n".join(lines)


def _funding_label(funding):
    turn = funding.majority_turn
    if turn == 0:
        return "funded now"
    if funding.within_horizon == 0:
        return f"unfunded in the next {HORIZON} turns"
    if turn is None:
        return f"{funding.within_horizon}/{funding.samples} samples within {HORIZON} turns"
    return f"about {turn} " + ("turn" if turn == 1 else "turns")


def describe_move(view, action):
    kind = action.kind
    if kind == "MARITIME_TRADE":
        move = f"Trade {_bundle(action.give)} for {_bundle(action.receive)} at the bank."
    elif kind == "BUY_DEVELOPMENT_CARD":
        move = "Buy a development card."
    elif kind in _BUILD_NAMES:
        verb = "Upgrade to" if kind == "BUILD_CITY" else "Build"
        move = f"{verb} {_BUILD_NAMES[kind]} {_location(action, view)}."
    else:
        return None
    return f"Compact256 with this hand after the roll: {move}"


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
        self.goal_key = None
        self.goal = None
        self.goal_text = (None, None)

    def _show(self, goal=None, detail=None, move=None):
        message = (goal, detail, move)
        if message != self.message:
            self.publish(*message)
            self.message = message

    def observe(self, view, *, ui=None):
        if ui is not None and (ui.dialog_stage is not None or ui.trade_rows):
            self._show()
            return
        projected = projected_turn(view) if view is not None else None
        if projected is None:
            self._show()
            return
        # Ignore raw capture revisions and feed edits.
        key = (projected.board, projected.buildings, projected.roads, projected.robber_tile,
               projected.players, projected.hand, projected.development, projected.bank,
               projected.development_cards_remaining)
        if key != self.goal_key:
            previous = self.goal.plan if self.goal is not None else None
            self.goal = select_goal(projected, previous)
            self.goal_text = (None, None) if self.goal is None else describe_goal(
                projected, self.goal, forecast=forecast_strategy(projected, self.goal.plan),
            )
            self.goal_key = key
        goal, detail = self.goal_text
        if view.context.turn_owner != view.player_id or len(projected.legal_actions) < 2:
            self._show(goal, detail)
            return

        # A concrete model recommendation is useful at the guest's roll prompt.
        # During opponents' turns the board goal is enough.
        if self.pending is not None and self.pending.done():
            error = self.pending.exception()
            if error is not None:
                _LOG.debug("Compact256 turn preview failed", exc_info=error)
            self.result = (self.requested, self.pending.result() if error is None else None)
            self.pending = None
        move = None
        if self.result is not None and self.result[0] == key:
            action = self.result[1]
            if action in projected.legal_actions:
                move = describe_move(projected, action)
        elif self.pending is None:
            self.requested = key
            self.pending = self.executor.submit(self.prepare_search(projected))
        self._show(goal, detail, move)

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)
        self._show()


def browser_panel(transport):
    from playwright.sync_api import Error

    def publish(goal, detail, move):
        try:
            transport.page.evaluate(_PANEL, {"url": transport.match_url, "goal": goal, "detail": detail, "move": move})
        except Error:
            # A detached/reloading tab should not interrupt live play.
            return

    return publish
