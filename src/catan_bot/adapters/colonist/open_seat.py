"""Encode public Colonist Classic geometry and verified actions for Open Seat."""

from collections import defaultdict
from itertools import product
from random import Random

from ...board import BoardSpec
from ...contracts import DEVELOPMENT_CARDS, RESOURCES, Action
from ..errors import PerceptionError

RESOURCE_NAMES = ("lumber", "brick", "wool", "grain", "ore")
_RESOURCE = dict(zip(RESOURCES, RESOURCE_NAMES, strict=True))
_TILES = dict(zip((*RESOURCES, "DESERT"), ("FO", "H", "P", "F", "M", "D"), strict=True))
_HARBORS = dict(zip(RESOURCES, ("HRL", "HRB", "HRW", "HRG", "HRO"), strict=True))
_SIMPLE = {
    "ROLL": "roll",
    "END_TURN": "end_turn",
    "BUY_DEVELOPMENT_CARD": "buy_development",
    "PLAY_KNIGHT_CARD": "play_knight",
    "PLAY_ROAD_BUILDING": "play_road_building",
}
_PROMPTS = {
    "BUILD_INITIAL_SETTLEMENT": "setup_settlement",
    "BUILD_INITIAL_ROAD": "setup_road",
    "DISCARD": "discard",
    "MOVE_ROBBER": "move_robber",
    "TRADE_RESPONSE": "answer_offer",
    "PLAY_TURN": "main",
}
_DEVELOPMENT_STOCK = (14, 2, 2, 2, 5)


class OpenSeatInventoryError(PerceptionError):
    """Visible or inferred card counts cannot be passed to the worker."""


def cards(vector, *, zeros=False):
    return {
        name: count
        for name, count in zip(RESOURCE_NAMES, vector, strict=True)
        if count or zeros
    }


class OpenSeatBoard:
    """Keep the browser's dense IDs while forming the protocol's geometric keys."""

    def __init__(self, board):
        self.tiles = tuple((tile.q, tile.r) for tile in board.tiles)
        classic = tuple(
            (q, r)
            for q, r in product(range(-3, 4), repeat=2)
            if max(abs(q), abs(r), abs(q + r)) <= 3
        )
        sea = tuple(hex_ for hex_ in classic if max(map(abs, (*hex_, sum(hex_)))) == 3)
        if set(self.tiles) != set(classic) - set(sea):
            raise PerceptionError("Open Seat requires the standard 19-tile Classic board")
        shell = BoardSpec.from_hexes(classic)
        neighbors = defaultdict(list)
        for hex_, vertices in zip(classic, shell.tile_vertices, strict=True):
            for vertex in vertices:
                neighbors[shell.vertices[vertex]].append(list(hex_))
        self.vertices = tuple(neighbors[vertex] for vertex in board.vertices)
        if any(len(vertex) != 3 for vertex in self.vertices):
            raise PerceptionError("a Classic intersection has no unique Open Seat key")
        self.paths = tuple(self._path(a, b) for a, b in board.edges)
        self._tiles = sorted(
            [
                {"tile": list(hex_), "tCode": _TILES[tile.resource], "rNumber": tile.number or None}
                for hex_, tile in zip(self.tiles, board.tiles, strict=True)
            ] + [{"tile": list(hex_), "tCode": "S", "rNumber": None} for hex_ in sea],
            key=lambda tile: tile["tile"],
        )
        self._harbors = sorted(
            [
                {"path": self._path(*port.vertices), "hCode": _HARBORS.get(port.resource, "HR")}
                for port in board.ports
            ],
            key=lambda harbor: harbor["path"],
        )

    def _path(self, a, b):
        return sorted((self.vertices[a], self.vertices[b]))

    def wire(self, robber):
        return {"tiles": self._tiles, "harbors": self._harbors, "robber": list(self.tiles[robber])}

    def move(self, action):
        kind = action.kind
        if kind in _SIMPLE:
            return [_SIMPLE[kind]]
        if kind in ("BUILD_SETTLEMENT", "BUILD_CITY"):
            return [kind.lower(), self.vertices[action.target]]
        if kind == "BUILD_ROAD":
            return ["build_road", self.paths[action.target]]
        if kind == "PLAY_MONOPOLY":
            return ["play_monopoly", _RESOURCE[action.resource]]
        if kind == "PLAY_YEAR_OF_PLENTY":
            resources = (_RESOURCE[r] for r in (action.resource, action.second_resource) if r is not None)
            return ["play_year_of_plenty", sorted(resources)]
        if kind == "MOVE_ROBBER":
            return ["move_robber", {"hex": list(self.tiles[action.target]), "victim": action.partner}]
        if kind == "MARITIME_TRADE":
            return ["bank_trade", {"give": cards(action.give), "get": cards(action.receive)}]
        if kind == "DISCARD_BATCH":
            return ["discard", cards(action.give)]
        if kind in ("ACCEPT_TRADE", "REJECT_TRADE"):
            return ["respond", {"accept": kind == "ACCEPT_TRADE"}]
        raise PerceptionError(f"no Open Seat move for {kind}")


def discard_menu(hand, count):
    return tuple(
        Action("DISCARD_BATCH", give=amounts)
        for amounts in product(*(range(min(held, count) + 1) for held in hand))
        if sum(amounts) == count
    )


def _allocate(pool, counts, rng):
    if min((*pool, *counts), default=0) < 0 or sum(counts) > sum(pool):
        raise OpenSeatInventoryError("public card counts cannot describe a legal Open Seat position")
    deck = [i for i, count in enumerate(pool) for _ in range(count)]
    rng.shuffle(deck)
    hands = []
    offset = 0
    for count in counts:
        hand = deck[offset : offset + count]
        hands.append(tuple(hand.count(i) for i in range(len(pool))))
        offset += count
    return hands


def public_hand_sample(view, required, rng):
    players = tuple(sorted(view.players, key=lambda player: player.player_id))
    if tuple(player.player_id for player in players) != (0, 1, 2, 3):
        raise OpenSeatInventoryError("Open Seat requires all four public seat counters")
    if view.bank is None:
        raise OpenSeatInventoryError("Open Seat requires the visible finite bank")
    own = view.player_id
    others = tuple(player for player in players if player.player_id != own)
    resources = [19 - stock - held for stock, held in zip(view.bank, view.hand, strict=True)]
    if players[own].resource_count != sum(view.hand) or (
        sum(resources) != sum(player.resource_count for player in others)
    ):
        raise OpenSeatInventoryError("visible hands and bank do not conserve resources")
    minima = [required.get(player.player_id, (0,) * 5) for player in others]
    rival_hands = _allocate(
        [count - sum(hand[i] for hand in minima) for i, count in enumerate(resources)],
        [player.resource_count - sum(minimum) for player, minimum in zip(others, minima, strict=True)],
        rng,
    )
    result = [None] * len(players)
    result[own] = view.hand
    for player, hand, minimum in zip(others, rival_hands, minima, strict=True):
        result[player.player_id] = tuple(a + b for a, b in zip(hand, minimum, strict=True))
    return tuple(result)


def open_seat_state(view, board, *, seed, offer=None, picking=False, required=None):
    """Build one hypothesis for the stock worker's full-state wire format.

    The exact own inventory and the public counters come from the observation.
    Rival card assignments are samples constrained by the bank and seat counts.
    """
    players = tuple(sorted(view.players, key=lambda player: player.player_id))
    own = view.player_id
    others = tuple(player for player in players if player.player_id != own)
    if view.development_cards_remaining is None:
        raise OpenSeatInventoryError("Open Seat requires the visible development card supply")
    rng = Random(seed)
    hands = public_hand_sample(view, required or {}, rng)
    development_pool = [
        stock - held for stock, held in zip(_DEVELOPMENT_STOCK, view.development, strict=True)
    ]
    development_pool[0] -= sum(player.played_knights for player in players)
    played = {player.player_id: {"knight": player.played_knights} for player in players}
    other_cards = {
        f"PLAY_{card}": (index, card.lower())
        for index, card in enumerate(DEVELOPMENT_CARDS[1:-1], start=1)
    }
    spent = sum(development_pool) - view.development_cards_remaining - sum(
        player.development_count for player in others
    )
    for event in reversed(view.events):
        if spent <= 0:
            break
        if event.kind not in other_cards or event.actor not in played:
            continue
        index, card = other_cards[event.kind]
        if development_pool[index] > 0:
            development_pool[index] -= 1
            spent -= 1
            actor_plays = played[event.actor]
            actor_plays[card] = actor_plays.get(card, 0) + 1
    rival_development = _allocate(development_pool, [player.development_count for player in others], rng)
    hidden = {player.player_id: development for player, development in zip(others, rival_development, strict=True)}
    ctx = view.context
    prompt = _PROMPTS[ctx.kind]
    if ctx.kind == "PLAY_TURN":
        prompt = "road_building" if ctx.free_roads else "main" if ctx.has_rolled else "roll"
    if picking:
        prompt = "pick_partner"
    encoded = []
    for player in players:
        hand = hands[player.player_id]
        development = hidden.get(player.player_id, view.development)
        encoded.append({
            "seat": player.player_id,
            "public_vp": player.victory_points,
            "vp": player.victory_points + development[-1],
            "hand": cards(hand, zeros=True),
            "development": {card.lower(): n for card, n in zip(DEVELOPMENT_CARDS, development, strict=True)},
            "hand_size": player.resource_count,
            "development_size": player.development_count,
            "played": played[player.player_id],
            "longest_road": player.longest_road,
            "has_longest_road": player.has_longest_road,
            "has_largest_army": player.has_largest_army,
            "pieces_left": {"roads": player.roads_left, "settlements": player.settlements_left,
                            "cities": player.cities_left},
        })
    buildings = {
        name: sorted([piece.owner, board.vertices[piece.vertex]] for piece in view.buildings if piece.level == level)
        for name, level in (("settlements", 1), ("cities", 2))
    }
    buildings["roads"] = sorted([road.owner, board.paths[road.edge]] for road in view.roads)
    return {
        "prompt": prompt,
        "current": ctx.actor,
        "on_turn": ctx.turn_owner,
        "turn": ctx.turn_number,
        "free_roads": ctx.free_roads,
        "robber": list(board.tiles[view.robber_tile]),
        "buildings": buildings,
        "bank": {**cards(view.bank, zeros=True), "development": view.development_cards_remaining},
        "players": encoded,
        "offer": offer,
    }
