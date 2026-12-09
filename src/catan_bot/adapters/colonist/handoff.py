"""Give the operator control of the verified tab until they request handback."""

import json
from contextlib import suppress
from dataclasses import asdict
from math import atan2, pi, sqrt
from statistics import mean

from ...contracts import RESOURCES
from ..errors import PerceptionError

_RESOURCE = dict(zip(RESOURCES, ("lumber", "brick", "wool", "grain", "ore"), strict=True))
_PANEL_ID = "catan-bot-human-handoff"
_PANEL = """
    ({id, matchUrl, action, instruction, reason, error}) => {
        if (location.href !== matchUrl) return false;
        let panel = document.getElementById(id);
        if (!panel) {
            panel = document.createElement('div');
            panel.id = id;
            panel.setAttribute('role', 'region');
            panel.setAttribute('aria-label', 'Human control');
            const root = panel.attachShadow({mode: 'open'});
            root.innerHTML = `
                <style>
                    :host { all: initial; position: fixed; bottom: 12px; left: 12px;
                        z-index: 2147483647; width: min(320px, calc(100vw - 24px));
                        background: #FFFFFF; color: #171717; border: 1px solid #171717;
                        font: 14px/1.45 "Helvetica Neue", Helvetica, Arial, sans-serif; }
                    details { padding: 12px; }
                    summary { cursor: pointer; font-weight: 700; }
                    p { margin: 8px 0; overflow-wrap: anywhere; }
                    #action { border-top: 1px solid #171717; padding-top: 8px; font-weight: 700; }
                    #reason { color: #4B4B4B; font-size: 12px; }
                    button { font: inherit; font-weight: 700; padding: 6px 10px;
                        background: #002FA7; color: #FFFFFF; border: 1px solid #002FA7;
                        cursor: pointer; }
                    button:focus-visible, summary:focus-visible { outline: 2px solid #002FA7;
                        outline-offset: 3px; }
                </style>
                <details open>
                    <summary>Bot paused. Your control.</summary>
                    <p id="action"></p>
                    <p id="instruction"></p>
                    <p id="reason"></p>
                    <p id="error" role="status" hidden></p>
                    <button type="button">Resume bot</button>
                </details>
            `;
            let resume = false;
            root.querySelector('button').addEventListener('click', event => {
                event.stopPropagation();
                if (event.isTrusted && location.href === matchUrl) resume = true;
            });
            panel.consumeResume = () => {
                const requested = resume;
                resume = false;
                return requested;
            };
            document.body.append(panel);
        }
        const root = panel.shadowRoot;
        for (const [key, value] of Object.entries({action, instruction, reason, error})) {
            const node = root.getElementById(key);
            if (node.textContent !== value) node.textContent = value;
            node.hidden = !value;
        }
        return panel.consumeResume();
    }
"""


def _bundle(cards):
    return ", ".join(f"{count} {_RESOURCE[resource]}"
                     for resource, count in zip(RESOURCES, cards, strict=True) if count)


def _location(action, view):
    def label(tile):
        return f"{tile.number} {_RESOURCE[tile.resource]}" if tile.resource in _RESOURCE else "desert"

    board = view.board
    if action.kind == "MOVE_ROBBER":
        return next((label(tile) for tile in board.tiles if tile.id == action.target), "")
    road = action.kind == "BUILD_ROAD"
    bindings = board.tile_edges if road else board.tile_vertices
    neighbors = [index for index, targets in enumerate(bindings) if action.target in targets]
    if not neighbors:
        return ""
    anchor = neighbors[0]
    tile_points = [board.vertices[vertex] for vertex in board.tile_vertices[anchor]]
    target_vertices = board.edges[action.target] if road else (action.target,)
    target_points = [board.vertices[vertex] for vertex in target_vertices]
    target_x, target_y = map(mean, zip(*target_points))
    tile_x, tile_y = map(mean, zip(*tile_points))
    angle = atan2((target_y - tile_y) / sqrt(3), target_x - tile_x)
    compass = ("right", "lower right", "bottom", "lower left", "left", "upper left", "top", "upper right")
    where = f"{compass[round(angle * 4 / pi) % len(compass)]} of {label(board.tiles[anchor])}"
    return " / ".join((where, *(label(board.tiles[index]) for index in neighbors[1:])))


def describe_action(action, view, names):
    if action is None:
        return "Check the current game state"
    label = {
        "ROLL": "Roll the dice",
        "DISCARD_BATCH": "Discard cards",
        "MARITIME_TRADE": "Trade with the bank",
        "ACCEPT_TRADE": "Mark willing to trade",
    }.get(action.kind, action.kind.replace("_", " ").capitalize())
    offer = view.context.offer if view is not None else None
    matching_offer = offer is not None and offer.offer_id == action.offer_id
    partner = action.partner
    if partner is None and matching_offer:
        partner = offer.proposer
    details = [label]
    if action.target is not None:
        location = _location(action, view) if view is not None else ""
        details.append(f"Target {action.target}" + (f" ({location})" if location else ""))
    if partner is not None:
        details.append(names.get(partner, f"Seat {partner + 1}"))
    if action.resource is not None:
        resources = (action.resource, action.second_resource)
        details.append(" + ".join(_RESOURCE[r] for r in resources if r is not None))
    give, receive = action.give, action.receive
    if matching_offer and action.kind == "ACCEPT_TRADE":
        give, receive = offer.receive, offer.give
    if any(give):
        verb = "Discard" if action.kind == "DISCARD_BATCH" else "Give"
        details.append(f"{verb} {_bundle(give)}")
    if any(receive):
        details.append(f"Receive {_bundle(receive)}")
    return ". ".join(details)


def _still_unresolved(before, after, action):
    """Recognize unchanged actionable state even if the feed advanced."""
    if before is None or action not in after.legal_actions:
        return False
    return (
        before.context.kind, before.context.turn_owner, before.context.has_rolled,
        before.hand, before.development, before.buildings, before.roads, before.robber_tile,
    ) == (
        after.context.kind, after.context.turn_owner, after.context.has_rolled,
        after.hand, after.development, after.buildings, after.roads, after.robber_tile,
    )


class HumanHandoff:
    def __init__(self, reader, *, after):
        self.reader = reader
        self.page = reader.transport.page
        self.match_url = reader.transport.match_url
        self.after = after

    def recover(self, policy, view, reason, result):
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeout

        action = result.action if result is not None else None
        status = result.status if result is not None else None
        description = describe_action(action, view, self.reader.handoff_player_names())
        instruction = {
            "ambiguous": "Input may have reached Colonist. Check the game before repeating the action.",
            "blocked": "The bot sent no input for this action. Take it if it is still legal.",
            "committed": "This action is already verified. Finish clearing the dialog, then resume.",
            "pending": "Check what Colonist accepted and finish or close the current dialog.",
        }.get(status, "Check what the game currently needs, then resume when ready.")
        print(json.dumps({
            "status": "human_handoff", "room": self.match_url,
            "action": asdict(action) if action is not None else None,
            "execution_status": status, "reason": reason, "instruction": instruction,
            "description": description,
        }), flush=True)

        def verify(current):
            if view is not None and (current.player_id, current.board) != (view.player_id, view.board):
                raise PerceptionError("Return to the original board and seat before resuming")
            if status == "ambiguous" and _still_unresolved(view, current, action):
                raise PerceptionError("The same action is still available. Resolve it in the game before resuming.")

        panel = {
            "id": _PANEL_ID, "matchUrl": self.match_url, "action": description, "instruction": instruction,
            "reason": " ".join(reason.split())[:240], "error": "",
        }
        announced = False
        try:
            while not self.page.is_closed():
                if self.page.url != self.match_url:
                    self.page.wait_for_timeout(250)
                    continue
                try:
                    requested = self.page.evaluate(_PANEL, panel)
                    if not announced:
                        self.page.bring_to_front()
                        announced = True
                except PlaywrightTimeout:
                    self.page.wait_for_timeout(250)
                    continue
                except PlaywrightError:
                    if self.page.is_closed():
                        break
                    if self.page.url == self.match_url:
                        raise
                    continue
                if requested:
                    try:
                        resumed = self.reader.resume_policy(policy, verify_handoff=verify)
                    except (PerceptionError, PlaywrightTimeout) as error:
                        panel["error"] = str(error)
                    else:
                        print(json.dumps({"status": "human_resumed", "room": self.match_url}), flush=True)
                        return resumed
                self.page.wait_for_timeout(250)
        finally:
            if not self.page.is_closed() and self.page.url == self.match_url:
                with suppress(PlaywrightError):
                    self.page.evaluate(
                        "({id, matchUrl}) => { if (location.href === matchUrl) document.getElementById(id)?.remove(); }",
                        {"id": _PANEL_ID, "matchUrl": self.match_url},
                    )
        raise PerceptionError("The browser tab closed during human control")
