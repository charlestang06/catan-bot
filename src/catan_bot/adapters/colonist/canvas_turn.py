"""Legal normal-turn menus and receipts for the rendered Classic board."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace
from itertools import product

from ...consequences import PUBLIC_BUILD_COSTS
from ...contracts import RESOURCES, Action, DecisionContext, PublicPlayer, VisibleEvent
from ...planner.road_plan_value import maritime_ratios
from ...settlement_sites import connectable_road_edges, connected_settlement_sites
from ..errors import PerceptionPending
from .canvas_development import CARD_TITLES
from .logs import LogHistory, LogToken
from .semantics import VisiblePlayerName, _parts, _resources, project_row
from .trade_terms import trade_post, trade_posts

BUILD_ASSET = {"BUILD_ROAD": "road", "BUILD_SETTLEMENT": "settlement", "BUILD_CITY": "city"}
BUILD_PROMPTS = {
    "Build Road": "BUILD_ROAD",
    "Build Settlement": "BUILD_SETTLEMENT",
    "Build City": "BUILD_CITY",
}
_MONOPOLY_RESOURCES = dict(zip(("lumber", "brick", "wool", "grain", "ore"), RESOURCES, strict=True))


def tool_point(ledger, asset):
    controls = [button.point for button in ledger.toolbar if button.asset == asset]
    return controls[0] if len(controls) == 1 else None


def _award_candidates(ledger, *, field, threshold):
    scores = [(getattr(player, field), player.color) for player in ledger.players]
    best = max(score for score, _ in scores)
    return [color for score, color in scores if score == best] if best >= threshold else [None]


def public_players(ledger, ids, buildings, roads):
    occupied = Counter(p.owner for p in roads)
    settlements = Counter(p.owner for p in buildings if p.level == 1)
    cities = Counter(p.owner for p in buildings if p.level == 2)
    award_options = product(
        _award_candidates(ledger, field="road", threshold=5),
        _award_candidates(ledger, field="army", threshold=3),
    )

    def score_agrees(player, road_owner, army_owner):
        seat = ids[player.color]
        public = settlements[seat] + 2 * cities[seat]
        public += 2 * ((player.color == road_owner) + (player.color == army_owner))
        if ledger.prompt == "Game End" and ledger.winner_color is not None and not player.guest:
            # Colonist can reveal opponents' victory-point cards in the final
            # seat counters. During play, these counters must reconcile exactly.
            return 0 <= player.points - public <= 5
        return player.points == public

    awards = [
        (road_owner, army_owner)
        for road_owner, army_owner in award_options
        if all(score_agrees(p, road_owner, army_owner) for p in ledger.players)
    ]
    if len(awards) != 1 or any(occupied[ids[p.color]] < p.road for p in ledger.players):
        raise PerceptionPending("board pieces and public awards have not settled")
    road_owner, army_owner = awards[0]
    guest = next(p for p in ledger.players if p.guest)
    for kind, maximum, count in (
        ("BUILD_ROAD", 15, occupied),
        ("BUILD_SETTLEMENT", 5, settlements),
        ("BUILD_CITY", 4, cities),
    ):
        stocks = [
            button.stock
            for button in ledger.toolbar
            if button.asset == f"{BUILD_ASSET[kind]}_{guest.color}" and button.stock is not None
        ]
        if stocks and stocks != [maximum - count[ids[guest.color]]]:
            raise PerceptionPending("visible guest piece supply disagrees with board occupancy")
    return tuple(
        sorted(
            (
                PublicPlayer(
                    ids[p.color],
                    p.points,
                    p.cards,
                    p.development,
                    15 - occupied[ids[p.color]],
                    5 - settlements[ids[p.color]],
                    4 - cities[ids[p.color]],
                    p.road,
                    p.army,
                    p.color == road_owner,
                    p.color == army_owner,
                )
                for p in ledger.players
            ),
            key=lambda player: player.player_id,
        )
    )


def _normal_phase(ledger, own):
    prompt = ledger.prompt
    if prompt == "Place Robber" and own:
        return "MOVE_ROBBER", True
    if prompt == "Roll Dice" and own:
        return "PLAY_TURN", False
    if prompt == "Select Cards to Discard" and own:
        return "DISCARD", True
    if own and (
        prompt in ("Your Turn", "Answer Trade", "Players Answering Trade", "Other Players Discarding")
        or prompt in BUILD_PROMPTS
    ):
        return "PLAY_TURN", True
    if not own:
        if prompt.casefold().endswith(" is rolling dice"):
            return "PLAY_TURN", False
        if prompt.endswith(("'s Turn", " Answering Trade", " Discarding")):
            return "PLAY_TURN", True
        if re.search(r" Placing [12] Roads?$", prompt):
            # Road Building can be played before the roll. The observer has
            # no legal decision during the opponent's free placements.
            return "PLAY_TURN", False
        if prompt.endswith((" is Placing Robber", " Moving Robber", " is Selecting Who to Rob")):
            return "MOVE_ROBBER", True
    raise PerceptionPending(f"normal-turn prompt is unresolved: {prompt}")


def robber_policy_view(view):
    """Omit self-only productive hexes if a legal move spares our production."""
    own = {piece.vertex for piece in view.buildings if piece.owner == view.player_id}
    rivals = {piece.vertex for piece in view.buildings if piece.owner != view.player_id}
    own_production = set()
    self_only = set()
    for target, (tile, vertices) in enumerate(zip(view.board.tiles, view.board.tile_vertices, strict=True)):
        if tile.number and not own.isdisjoint(vertices):
            own_production.add(target)
            if rivals.isdisjoint(vertices):
                self_only.add(target)
    if not self_only or not any(
        action.kind == "MOVE_ROBBER" and action.target not in own_production
        for action in view.legal_actions
    ):
        return view
    choices = tuple(
        action for action in view.legal_actions
        if action.kind != "MOVE_ROBBER" or action.target not in self_only
    )
    return replace(view, legal_actions=choices)


def _normal_menu(view, ledger):
    if ledger.prompt in ("Answer Trade", "Players Answering Trade", "Other Players Discarding"):
        return ()
    own = next(p for p in view.players if p.player_id == view.player_id)
    if view.context.kind == "MOVE_ROBBER":
        actions = []
        for tile, vertices in enumerate(view.board.tile_vertices):
            if tile == view.robber_tile:
                continue
            opponents = sorted(
                {
                    b.owner
                    for b in view.buildings
                    if b.vertex in vertices
                    and b.owner != own.player_id
                    and view.players[b.owner].resource_count
                }
            )
            actions.extend(
                Action("MOVE_ROBBER", target=tile, partner=partner) for partner in opponents
            )
            if not opponents:
                actions.append(Action("MOVE_ROBBER", target=tile))
        return tuple(actions)
    if view.context.free_roads:
        return (
            tuple(
                Action("BUILD_ROAD", target=edge)
                for edge in connectable_road_edges(
                    view.board,
                    view.buildings,
                    view.roads,
                    view.player_id,
                )
            )
            if own.roads_left
            else ()
        )
    if not view.context.has_rolled:
        return (Action("ROLL"),) if ledger.roll is not None else ()
    return main_purchase_menu(view, ledger)


def purchase_targets(view):
    own = next(p for p in view.players if p.player_id == view.player_id)
    return {
        "BUILD_ROAD": connectable_road_edges(view.board, view.buildings, view.roads, view.player_id)
        if own.roads_left
        else (),
        "BUILD_SETTLEMENT": connected_settlement_sites(
            view.board, view.buildings, view.roads, view.player_id
        )
        if own.settlements_left
        else (),
        "BUILD_CITY": tuple(
            b.vertex for b in view.buildings if b.owner == own.player_id and b.level == 1
        )
        if own.cities_left
        else (),
    }


def main_purchase_menu(view, ledger=None):
    """Project main-phase purchases from public state, optionally checking live controls."""

    def enabled(asset):
        return ledger is None or tool_point(ledger, asset) is not None

    color = ledger.turn_color if ledger is not None else ""
    deck = ledger.deck if ledger is not None else view.development_cards_remaining
    actions = [
        Action(kind, target=target)
        for kind, legal in purchase_targets(view).items()
        if enabled(f"{BUILD_ASSET[kind]}_{color}")
        and all(h >= cost for h, cost in zip(view.hand, PUBLIC_BUILD_COSTS[kind], strict=True))
        for target in legal
    ]
    if view.bank is not None and enabled("icon_trade"):
        ports = {site: port for port in view.board.ports for site in port.vertices}
        ratios = maritime_ratios(
            ports, (b.vertex for b in view.buildings if b.owner == view.player_id)
        )
        for i, stock in enumerate(view.hand):
            if stock < ratios[i]:
                continue
            for j, remaining in enumerate(view.bank):
                if i != j and remaining:
                    give = tuple(int(ratios[i]) if k == i else 0 for k in range(5))
                    receive = tuple(int(k == j) for k in range(5))
                    actions.append(Action("MARITIME_TRADE", give=give, receive=receive))
    if enabled("icon_pass_turn"):
        actions.append(Action("END_TURN"))
    if (
        deck is not None and deck > 0
        and enabled("card_devcardback")
        and all(
            held >= amount
            for held, amount in zip(
                view.hand,
                PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"],
                strict=True,
            )
        )
    ):
        actions.append(Action("BUY_DEVELOPMENT_CARD"))
    return tuple(actions)


def normal_view(view, ledger, position, ids, *, rolled_before_card=None):
    players = public_players(ledger, ids, view.buildings, view.roads)
    if ledger.hand is None:
        raise PerceptionPending("the visible resource inventory disagrees with the player's card count")
    if ledger.development is None:
        raise PerceptionPending("the visible development cards disagree with the player's card count")
    if position.robber_tile is None:
        raise PerceptionPending("the robber's location is unresolved")
    if sum(ledger.bank) + sum(player.resource_count for player in players) != 95:
        raise PerceptionPending("resource counters have not settled")
    if ledger.winner_color is not None:
        winner = ids[ledger.winner_color]
        winner_score = players[winner].victory_points
        if winner == view.player_id:
            winner_score += ledger.development[-1]
        elif ledger.winner_score is not None:
            winner_score = ledger.winner_score
        if winner_score < view.rules.victory_points:
            raise PerceptionPending("the displayed winner's score has not settled")
        return replace(
            view,
            context=DecisionContext("GAME_END", winner, winner, 0, has_rolled=True),
            players=players,
            robber_tile=position.robber_tile,
            hand=ledger.hand,
            development=ledger.development,
            legal_actions=(),
        )
    own = view.player_id == view.context.actor
    free = re.fullmatch(r"Place ([12]) Roads?", ledger.prompt) if own else None
    if free is not None:
        if rolled_before_card is None:
            raise PerceptionPending("free roads need the recorded starting card decision")
        phase, rolled = "PLAY_TURN", rolled_before_card
    else:
        phase, rolled = _normal_phase(ledger, own)
    if phase == "MOVE_ROBBER" and own and rolled_before_card is not None:
        rolled = rolled_before_card
    remaining = 0
    if phase == "DISCARD":
        if (
            ledger.discard is None
            or ledger.discard.required != sum(ledger.hand) // 2
            or (sum(ledger.hand) <= view.rules.robber_discard_threshold)
        ):
            raise PerceptionPending("waiting for the verified discard requirement")
        remaining = ledger.discard.required
    view = replace(
        view,
        context=DecisionContext(
            phase,
            view.context.actor,
            view.context.actor,
            0,
            has_rolled=rolled,
            discard_remaining=remaining,
            free_roads=int(free[1]) if free else 0,
            eligible_partners=tuple(
                player.player_id for player in players if player.player_id != view.player_id
            )
            if own
            else (),
        ),
        players=players,
        robber_tile=position.robber_tile,
        hand=ledger.hand,
        development=ledger.development,
    )
    if phase == "DISCARD":
        return view
    return replace(view, legal_actions=_normal_menu(view, ledger) if own else ())


class CanvasReceipts:
    def __init__(self):
        self.history = LogHistory()
        self.events = ()
        self.hand_events = ()
        self.hand_continuous = False
        self.turns = 0
        self.on_trade = None

    def updated(self, ledger, ids, version, *, confirmed_monopoly=None, before_roll=None):
        update = self.history.ingest(ledger.feed)
        self.hand_continuous = update.status in ("overlap", "unchanged")
        player_names = [p.name for p in ledger.players if p.name]
        names = tuple(
            VisiblePlayerName(p.name, ids[p.color])
            for p in ledger.players
            if p.name and player_names.count(p.name) == 1
        )
        appended = []
        prior_index = len(ledger.feed.rows) - len(update.new_rows) - 1
        prior = ledger.feed.rows[prior_index] if prior_index >= 0 else None
        for previous, row in zip((prior, *update.new_rows), update.new_rows):
            candidate = project_row(row, names).candidate
            if candidate is not None and candidate.actor is not None:
                if candidate.kind == "roll":
                    self.turns += 1
                    appended.append(
                        VisibleEvent(
                            version, "DICE_ROLL", actor=candidate.actor, count=sum(candidate.dice)
                        )
                    )
                if candidate.kind == "bank_trade" and not (
                    candidate.give.unknown_count or candidate.receive.unknown_count
                ):
                    appended.append(
                        VisibleEvent(
                            version,
                            "MARITIME_TRADE",
                            actor=candidate.actor,
                            give=candidate.give.known,
                            receive=candidate.receive.known,
                        )
                    )
                if candidate.kind == "production" and not candidate.receive.unknown_count:
                    appended.append(
                        VisibleEvent(
                            version, "RESOURCE_GAIN", actor=candidate.actor,
                            receive=candidate.receive.known,
                        )
                    )
                continue
            domestic = _domestic_receipt(row, names, version)
            if domestic is not None:
                if self.on_trade is not None and update.status != "initial":
                    self.on_trade(domestic)
                appended.append(domestic)
                continue
            purchase = _development_purchase(row, names, version)
            if purchase is not None:
                appended.append(purchase)
                continue
            use = _development_use(row, names, version, confirmed_monopoly)
            if use is not None:
                appended.append(use)
                continue
            monopoly = _monopoly_transfer(previous, row, names, version)
            if monopoly is not None:
                appended.append(monopoly)
                continue
            discard = _discard_receipt(row, names, version)
            if discard is not None:
                appended.append(discard)
                continue
            parts = _parts(row)
            concealed = _concealed_discard(parts, names, version)
            if concealed is not None:
                appended.append(concealed)
                continue
            if (post := trade_post(row)) is not None and post.exact:
                actor = next(
                    (name.player_id for name in names if " ".join(name.name.split()) == post.proposer),
                    None,
                )
                if actor is not None:
                    appended.append(VisibleEvent(
                        version, "HAND_OFFER", actor=actor, give=post.give.known, receive=post.receive.known,
                    ))
                continue
            if len(parts) == 3 and (
                isinstance(parts[0], str)
                and isinstance(parts[1], LogToken)
                and parts[1].resource in RESOURCES
                and isinstance(parts[2], str)
            ):
                beginning, card, ending = parts
                guest = next(p for p in ledger.players if p.guest)
                guest_id = ids[guest.color]
                transfers = [
                    (guest_id, n.player_id)
                    for n in names
                    if beginning == "You stole" and ending == f"from {' '.join(n.name.split())}"
                ] + [
                    (n.player_id, guest_id)
                    for n in names
                    if beginning == f"{' '.join(n.name.split())} stole" and ending == "from you"
                ]
                if len(transfers) == 1:
                    actor, recipient = transfers[0]
                    appended.append(
                        VisibleEvent(
                            version,
                            "STEAL",
                            actor=actor,
                            recipient=recipient,
                            resource=card.resource,
                            count=1,
                        )
                    )
        if before_roll is not None and update.status in ("gap", "ambiguous"):
            guest = next(p for p in ledger.players if p.guest)

            def latest_roll(feed):
                for row in reversed(feed.rows):
                    roll = project_row(row, names).candidate
                    if roll is not None and roll.kind == "roll":
                        return roll
                return None

            old = latest_roll(before_roll.feed)
            current = latest_roll(ledger.feed)
            previous_actor = next(
                (event.actor for event in reversed(self.events) if event.kind == "DICE_ROLL"), None
            )
            guest_id = ids[guest.color]
            if (
                current is not None and current.actor == guest_id
                and (old.actor if old is not None else previous_actor) != guest_id
            ):
                self.turns += 1
                appended.append(
                    VisibleEvent(version, "DICE_ROLL", actor=current.actor, count=sum(current.dice))
                )
        self.hand_events = tuple(appended)
        self.events = (*self.events[-100:], *(
            event for event in appended if event.kind not in ("HAND_OFFER", "HAND_HIDDEN_DISCARD")
        ))
        return self.events


def _domestic_receipt(row, names, version):
    # Trade terms come from the two ordered groups of icons, never the text of
    # the offer or the color of an acknowledgement button.
    parts: list[str | LogToken] = []
    for token in row.tokens:
        if token.kind == "text":
            if parts and isinstance(parts[-1], str):
                parts[-1] += token.value
            else:
                parts.append(token.value)
        else:
            parts.append(token)
    parts = [
        p.strip() if isinstance(p, str) else p for p in parts if not isinstance(p, str) or p.strip()
    ]
    if len(parts) < 5 or not isinstance(parts[0], str) or not isinstance(parts[-1], str):
        return None
    source = re.fullmatch(r"(.+) +gave", parts[0])
    target = re.fullmatch(r"from +(.+)", parts[-1])
    delimiters = [index for index, part in enumerate(parts) if part == "and got"]
    if source is None or target is None or len(delimiters) != 1:
        return None
    by_name = {" ".join(p.name.split()): p.player_id for p in names}
    actor = by_name.get(" ".join(source[1].split()))
    recipient = by_name.get(" ".join(target[1].split()))
    if actor is None or recipient is None or actor == recipient:
        return None
    (split,) = delimiters
    cards = (parts[1:split], parts[split + 1 : -1])
    if not all(cards) or any(
        not isinstance(card, LogToken) or card.resource not in RESOURCES
        for bundle in cards
        for card in bundle
    ):
        return None
    give, receive = (
        tuple(sum(card.resource == resource for card in bundle) for resource in RESOURCES)
        for bundle in cards
    )
    return VisibleEvent(
        version, "DOMESTIC_TRADE", actor=actor, recipient=recipient, give=give, receive=receive
    )


def _development_purchase(row, names, version):
    icons = tuple(token for token in row.tokens if token.kind == "icon")
    if len(icons) != 1 or icons[0].category != "development_card":
        return None
    text = " ".join("".join(t.value for t in row.tokens if t.kind == "text").split())
    actors = tuple(
        name.player_id for name in names if text == f"{' '.join(name.name.split())} bought"
    )
    if len(actors) != 1:
        return None
    return VisibleEvent(version, "BUY_DEVELOPMENT_CARD", actor=actors[0], count=1)


def _development_use(row, names, version, confirmed_monopoly):
    icons = tuple(token for token in row.tokens if token.kind == "icon")
    if len(icons) != 1:
        return None
    card = next(
        ((kind, title) for kind, title in CARD_TITLES.items() if title == icons[0].value), None
    )
    if card is None:
        return None
    kind, title = card
    text = " ".join("".join(part.value for part in row.tokens if part.kind == "text").split())
    actors = [
        name.player_id for name in names if text == f"{' '.join(name.name.split())} used {title}"
    ]
    if len(actors) != 1:
        return None
    resource = None
    if (
        kind == "PLAY_MONOPOLY"
        and confirmed_monopoly is not None
        and confirmed_monopoly[0] == actors[0]
    ):
        resource = confirmed_monopoly[1]
    return VisibleEvent(version, kind, actor=actors[0], resource=resource, count=1)


def _monopoly_transfer(previous, row, names, version):
    parts = _parts(row)
    if (
        previous is None or len(parts) != 2 or not isinstance(parts[0], str)
        or not isinstance(parts[1], LogToken) or parts[1].kind != "icon"
    ):
        return None
    resource = _MONOPOLY_RESOURCES.get(parts[1].value)
    transfer = re.fullmatch(r"(.+) stole (0|[1-9][0-9]?)", parts[0])
    if resource is None or transfer is None or int(transfer[2]) > 19:
        return None
    declared = _development_use(previous, names, version, None)
    if declared is None or declared.kind != "PLAY_MONOPOLY":
        return None
    if not any(name.player_id == declared.actor and " ".join(name.name.split()) == transfer[1]
               for name in names):
        return None
    return VisibleEvent(
        version, "MONOPOLY_TRANSFER", actor=declared.actor, resource=resource, count=int(transfer[2]),
    )


def _discard_receipt(row, names, version):
    icons = tuple(token for token in row.tokens if token.kind == "icon")
    if not icons or any(card.resource not in RESOURCES for card in icons):
        return None
    text = " ".join("".join(t.value for t in row.tokens if t.kind == "text").split())
    actors = [
        name.player_id for name in names if text == f"{' '.join(name.name.split())} discarded"
    ]
    if len(actors) != 1:
        return None
    give = tuple(sum(card.resource == resource for card in icons) for resource in RESOURCES)
    return VisibleEvent(version, "DISCARD_BATCH", actor=actors[0], count=sum(give), give=give)


def _concealed_discard(parts, names, version):
    if not parts or not isinstance(parts[0], str):
        return None
    match = re.fullmatch(r"(.+) discarded(?: ([1-9][0-9]?) cards?)?", parts[0])
    if match is None:
        return None
    actor = next((n.player_id for n in names if " ".join(n.name.split()) == match[1]), None)
    if actor is None:
        return None
    if match[2] is not None and len(parts) == 1:
        return VisibleEvent(version, "HAND_HIDDEN_DISCARD", actor=actor, count=int(match[2]))
    evidence, _ = _resources(parts[1:])
    if evidence is not None and evidence.unknown_count:
        return VisibleEvent(
            version, "HAND_HIDDEN_DISCARD", actor=actor,
            count=evidence.unknown_count, give=evidence.known,
        )
    return None


def visible_offer_post(before, after, guest, action):
    """Recognize the exact new offer in the rendered feed."""
    if not guest:
        return False
    author = " ".join(guest.split())
    matches = sum(
        post.proposer == author and post.recipient is None and post.exact
        and post.give.matches(action.give) and post.receive.matches(action.receive)
        for post in trade_posts(before, after)
    )
    return matches == 1


def visible_robber_destination(before, after, guest, board):
    """Use a named move receipt when the victim chooser masks the board."""
    if not guest:
        return None
    author = f"{' '.join(guest.split())} moved Robber"
    terrain = dict(zip(("lumber", "brick", "wool", "grain", "ore"), RESOURCES, strict=True))
    history = LogHistory()
    history.ingest(before)
    moves = []
    for row in history.ingest(after).new_rows:
        parts = _parts(row)
        if len(parts) != 5 or parts[0] != author or parts[2] != "to":
            continue
        marker, number, tile = parts[1], parts[3], parts[4]
        if not all(isinstance(part, LogToken) for part in (marker, number, tile)):
            continue
        if marker.value != "robber":
            continue
        label = re.fullmatch(r"(lumber|brick|wool|grain|ore) tile", tile.value)
        pip = re.fullmatch(r"prob_([2-9]|1[012])", number.value)
        if label is None or pip is None:
            continue
        matches = [
            candidate.id for candidate in board.tiles
            if candidate.resource == terrain[label[1]] and candidate.number == int(pip[1])
        ]
        if len(matches) == 1:
            moves.append(matches[0])
    return moves[0] if len(moves) == 1 else None
