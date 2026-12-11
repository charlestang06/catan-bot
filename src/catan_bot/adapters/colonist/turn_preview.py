"""Show a private Compact256 preview on the verified Colonist match tab."""

import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from ...contracts import Action, DecisionContext
from ...planner.strategy_preview import HORIZON, forecast_strategy
from ...planner.v9_planning import AWARD, CITY, plan_cost, strategic_goals
from .canvas_turn import main_purchase_menu
from .handoff import _bundle, _location
from .opening_preview import SETUP, describe_opening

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
                        padding: 12px 13px; border: 1px solid #8B9D83; border-radius: 16px;
                        background: #E8DCC7; color: #343b26; font: 14px/1.35 Georgia, serif; }
                    h2 { margin: 0; font: 700 18px Georgia, serif; color: #475128; }
                    p { margin: 3px 0; }
                    [hidden] { display: none !important; }
                    #target, #move { font-size: 12px; color: #52573f; }
                    #funding { color: #475128; font-size: 12px; font-weight: 700; margin: 6px 0; }
                    #opening { display: grid; gap: 6px; margin-top: 7px; font-size: 12px; }
                    .choice { padding: 6px 8px; border-radius: 10px; border: 1px solid #8B9D83;
                        background: #dfd1b4; }
                    .choice.pick { background: #e5dfc2; border-color: #606C38; }
                    .choice-head { display: flex; align-items: baseline; gap: 5px; flex-wrap: wrap; }
                    .choice-head strong { color: #475128; }
                    .choice-head span { color: #52573f; }
                    .tiles { display: flex; gap: 5px; margin: 4px 0; }
                    .tile { display: grid; grid-auto-flow: column; align-items: center;
                        gap: 2px; border-radius: 6px; padding: 1px 3px; background: #D4B895;
                        color: #272b20; font-size: 11px; }
                    .tile[data-resource="lumber"] { background: #9CA989; }
                    .tile[data-resource="brick"] { background: #D49479; }
                    .tile[data-resource="wool"] { background: #C7C9A3; }
                    .tile[data-resource="grain"] { background: #DFBC78; }
                    .tile[data-resource="ore"] { background: #B0AD99; }
                    .tile canvas { width: 19px; height: 19px; }
                    .tile-number { font-weight: 700; font-variant-numeric: tabular-nums; min-width: 13px; }
                    .tile[data-hot] .tile-number { color: #7a3024; }
                    .choice-metrics { color: #52573f; }
                    .choice-note { margin: 3px 0 0; padding-left: 14px; }
                    .choice-note li::before { display: none; }
                    #comparison { color: #475128; margin: 7px 0 0; font-size: 12px; }
                    #cost, #stats, .step { display: flex; align-items: baseline; gap: 5px; }
                    #cost, #stats { flex-wrap: wrap; font-size: 12px; margin: 5px 0; }
                    .chip { background: #D4B895; border-radius: 16px; padding: 0 6px; }
                    #cost { display: block; margin: 8px 0; }
                    .cost-title { margin: 0 0 4px; color: #52573f; }
                    .cards { display: flex; flex-wrap: wrap; gap: 5px; }
                    .card { position: relative; display: grid; justify-items: center; align-content: end;
                        width: 42px; height: 56px; box-sizing: border-box; padding: 3px;
                        border: 1px solid #6c624850; border-radius: 8px; background: #D4B895;
                        color: #272b20; box-shadow: 0 1px 2px #343b2633; font-size: 10px; }
                    .card[data-resource="lumber"] { background: #9CA989; }
                    .card[data-resource="brick"] { background: #D49479; }
                    .card[data-resource="wool"] { background: #C7C9A3; }
                    .card[data-resource="grain"] { background: #DFBC78; }
                    .card[data-resource="ore"] { background: #B0AD99; }
                    .card canvas { width: 30px; height: 30px; }
                    .count { position: absolute; top: 3px; right: 3px; min-width: 12px; text-align: center;
                        background: #E8DCC7; border-radius: 4px; font-weight: 700; }
                    ol { list-style: none; margin: 7px 0 4px 4px; padding: 0 0 0 9px;
                        border-left: 1px solid #606C38; }
                    li { position: relative; margin: 3px 0; font-size: 12px; }
                    li::before { content: ''; position: absolute; left: -12px; top: 6px;
                        width: 5px; height: 5px; border-radius: 50%; background: #606C38; }
                    li small { display: block; color: #52573f; }
                    #move { padding-top: 4px; border-top: 1px solid #8B9D83; }
                </style>
                <h2 id="goal"></h2>
                <p id="target"></p>
                <div id="opening"></div>
                <div id="stats"></div>
                <p id="funding"></p>
                <div id="cost"></div>
                <h3 id="comparison"></h3>
                <ol id="steps" aria-label="Projected build order"></ol>
                <p id="move"></p>
            `;
            document.body.append(panel);
        }
        const root = panel.shadowRoot;
        const write = (id, text) => {
            const node = root.getElementById(id);
            node.hidden = !text;
            node.textContent = text || '';
        };
        const make = (tag, text, className) => {
            const node = document.createElement(tag);
            node.textContent = text;
            node.className = className || '';
            return node;
        };
        function drawResource(ctx, resource) {
            ctx.scale(2, 2);
            ctx.lineCap = 'round';
            ctx.lineJoin = 'round';
            const round = (x, y, r, fill) => {
                ctx.beginPath(); ctx.arc(x, y, r, 0, 2 * Math.PI); ctx.fillStyle = fill; ctx.fill();
            };
            const shape = (points, fill) => {
                ctx.beginPath(); ctx.moveTo(...points[0]);
                for (const point of points.slice(1)) ctx.lineTo(...point);
                ctx.closePath(); ctx.fillStyle = fill; ctx.fill();
            };
            if (resource === 'lumber') {
                for (const [x, y] of [[6, 17], [14, 18], [10, 10]]) {
                    shape([[x, y - 3], [x + 9, y - 6], [x + 11, y], [x, y + 3]], '#59442b');
                    round(x, y, 3.7, '#805a35');
                    round(x, y, 2.3, '#d7ad6d');
                    round(x, y, 0.9, '#805a35');
                }
            } else if (resource === 'brick') {
                for (const [x, y] of [[3, 16], [16, 16], [9, 9]]) {
                    ctx.fillStyle = '#904533'; ctx.fillRect(x, y, 11, 5);
                    ctx.fillStyle = '#e5a189'; ctx.fillRect(x, y, 11, 1.5);
                }
            } else if (resource === 'wool') {
                ctx.fillStyle = '#524936'; ctx.fillRect(10, 19, 2, 6); ctx.fillRect(18, 19, 2, 6);
                for (const [x, y] of [[10, 15], [14, 11], [19, 13], [17, 17], [12, 17]]) {
                    round(x, y, 5, '#eee1b8');
                }
                round(22, 16, 4, '#524936'); round(23, 15, 0.8, '#eee1b8');
            } else if (resource === 'grain') {
                ctx.strokeStyle = '#765222'; ctx.lineWidth = 1.8;
                ctx.beginPath(); ctx.moveTo(12, 24); ctx.lineTo(17, 6); ctx.stroke();
                for (const [x, y] of [[13, 11], [18, 9], [12, 16], [17, 14], [16, 5]]) {
                    round(x, y, 2.6, '#a77529');
                }
            } else {
                shape([[4, 21], [8, 10], [18, 6], [25, 15], [22, 24], [10, 25]], '#554f42');
                shape([[8, 10], [18, 6], [25, 15], [14, 15]], '#8b8270');
                shape([[14, 15], [25, 15], [22, 24], [10, 25]], '#6c6455');
            }
        }
        function illustration(resource) {
            const art = document.createElement('canvas');
            art.width = art.height = 60;
            art.setAttribute('aria-hidden', 'true');
            drawResource(art.getContext('2d'), resource);
            return art;
        }
        const opening = root.getElementById('opening');
        const choices = detail?.opening || [];
        opening.hidden = !choices.length;
        opening.replaceChildren(...choices.map(({tiles, direction, metrics, notes}, index) => {
            const choice = make('div', '', index ? 'choice' : 'choice pick');
            const heading = make('div', '', 'choice-head');
            heading.append(make('strong', index ? `Option ${index}` : 'Compact256 pick'), make('span', direction));
            const resources = make('div', '', 'tiles');
            for (const {number, resource} of tiles) {
                const tile = make('span', '', 'tile');
                tile.dataset.resource = resource;
                tile.setAttribute('aria-label', number ? `${number} ${resource}` : 'Desert');
                tile.title = number ? `${number} ${resource}` : 'Desert';
                if (number === 6 || number === 8) tile.dataset.hot = '';
                if (resource !== 'desert') {
                    tile.append(illustration(resource), make('span', number, 'tile-number'), make('span', resource));
                } else {
                    tile.append(make('span', 'Desert'));
                }
                resources.append(tile);
            }
            choice.append(heading, resources, make('div', metrics.join(' · '), 'choice-metrics'));
            if (notes?.length) {
                const why = make('ul', '', 'choice-note');
                why.append(...notes.map(note => make('li', note)));
                choice.append(why);
            }
            return choice;
        }));
        write('goal', goal || 'Next turn');
        write('target', detail?.target);
        write('funding', detail?.funding);
        write('move', move);
        const stats = root.getElementById('stats');
        const gains = detail?.stats || [];
        stats.hidden = !gains.length;
        stats.replaceChildren(...gains.map(gain => make('span', gain, 'chip')));
        const cost = root.getElementById('cost');
        const missing = detail?.missing || [];
        cost.hidden = !missing.length;
        const cards = make('div', '', 'cards');
        for (const value of missing) {
            const [count, resource] = value.split(' ');
            const card = make('span', '', 'card');
            card.dataset.resource = resource;
            const name = resource[0].toUpperCase() + resource.slice(1);
            card.append(make('span', count, 'count'), illustration(resource), make('span', name));
            cards.append(card);
        }
        cost.replaceChildren(make('p', 'Need for this goal', 'cost-title'), cards);
        const steps = root.getElementById('steps');
        const rows = detail?.steps || [];
        write('comparison', rows.length ? detail?.listLabel : null);
        steps.setAttribute('aria-label', detail?.listLabel || 'Projected build order');
        steps.hidden = !rows.length;
        steps.replaceChildren(...rows.map(({label, location}) => {
            const line = make('li', '');
            const row = make('div', '', 'step');
            row.append(make('strong', label));
            line.append(row);
            if (location) line.append(make('small', location));
            return line;
        }));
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


def _goal_label(view, plan):
    if plan.kind == AWARD:
        return "Longest Road", f"{plan.award_length}-road trail"
    location = _location(Action(plan.kind, target=plan.target), view)
    if plan.kind == CITY:
        return "City upgrade", location
    port = next((port for port in view.board.ports if plan.target in port.vertices), None)
    if port is not None:
        rate = "3:1 port" if port.resource is None else f"2:1 {port.resource.lower()} port"
        location = f"{location} · {rate}"
    return "Settlement", location


def describe_goal(view, quote, *, forecast=None):
    plan = quote.plan
    goal, target = _goal_label(view, plan)
    missing = _bundle(_shortfall(view.hand, plan_cost(plan)))
    steps = []
    if forecast is not None:
        for step in forecast.steps:
            if step.kind == "BUILD_ROAD":
                label, location = "Build road", _location(step, view)
            else:
                label, location = ("Settle" if step.kind == "BUILD_SETTLEMENT" else "Upgrade"), None
            steps.append({"label": label, "location": location})
        if forecast.follow_up is not None:
            next_label, location = _goal_label(view, forecast.follow_up)
            count = forecast.follow_up.roads
            if count:
                location += f" · {count} " + ("road" if count == 1 else "roads")
            steps.append({"label": f"Then {next_label.lower()}", "location": location})
    if not steps and plan.roads:
        steps.append({"label": "Build road", "location": _location(Action("BUILD_ROAD", target=plan.first_edge), view)})
    funding = "Funded now" if not missing else None
    if missing and forecast is not None and forecast.funding:
        funding = _funding_text(forecast.funding[-1])
    return goal, {"target": target, "stats": _goal_stats(view, plan), "funding": funding,
                  "missing": missing.split(", ") if missing else [], "steps": steps}


def _funding_text(funding):
    turn = funding.majority_turn if funding.majority_turn is not None else HORIZON
    count = funding.by_majority_turn if funding.by_majority_turn is not None else funding.within_horizon
    turns = "1 turn" if turn == 1 else f"{turn} turns"
    if count == 0:
        return f"No samples funded within {turns}"
    if count == funding.samples:
        return f"All samples funded within {turns}"
    percent = min(95, max(5, 5 * round(20 * count / funding.samples)))
    return f"~{percent}% chance to afford within {turns}"


def _goal_stats(view, plan):
    if plan.kind == AWARD:
        return ["+2 VP", f"{plan.roads} roads to claim"]
    added_cards = Counter(
        tile.number for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True)
        if tile.number and tile.id != view.robber_tile and plan.target in vertices
    )
    stats = ["+1 VP"]
    for count in sorted(set(added_cards.values())):
        rolls = ", ".join(str(number) for number in sorted(added_cards) if added_cards[number] == count)
        unit = "card" if count == 1 else "cards"
        stats.append(f"+{count} {unit} on {rolls}")
    return stats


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
    return f"Compact256 post-roll: {move}"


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
        self.opening = None

    def _show(self, goal=None, detail=None, move=None):
        message = (goal, detail, move)
        if message != self.message:
            self.publish(*message)
            self.message = message

    def observe(self, view, *, ui=None):
        if ui is not None and (ui.dialog_stage is not None or ui.trade_rows):
            self._show()
            return
        if view is not None and view.context.kind in SETUP:
            self._show(*(self.opening or ()))
            return
        if view is not None:
            self.opening = None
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

    def show_opening(self, view, selected):
        if view.context.kind not in SETUP:
            return
        self.opening = None
        if isinstance(selected, Action):
            try:
                self.opening = describe_opening(view, selected)
            except ValueError:
                _LOG.debug("Opening preview could not compare this menu", exc_info=True)
        self._show(*(self.opening or ()))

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
