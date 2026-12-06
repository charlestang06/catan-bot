"""Open Seat inputs built solely from the seat-facing native Observation."""

from functools import lru_cache

from ..contracts import DEVELOPMENT_CARDS, RESOURCES
from .observations import native_seat_order

NAMES = dict(zip(RESOURCES, ("lumber", "brick", "wool", "grain", "ore"), strict=True))
TERRAIN = dict(zip((*RESOURCES, "DESERT"), ("FO", "H", "P", "F", "M", "D"), strict=True))
HARBOR = dict(zip((*RESOURCES, None), ("HRL", "HRB", "HRW", "HRG", "HRO", "HR"), strict=True))
OFFSETS = ((0, -2), (1, -1), (1, 1), (0, 2), (-1, 1), (-1, -1))
SIMPLE = {
    "ROLL": "roll",
    "END_TURN": "end_turn",
    "BUY_DEVELOPMENT_CARD": "buy_development",
    "PLAY_KNIGHT_CARD": "play_knight",
    "PLAY_ROAD_BUILDING": "play_road_building",
}
SETUP = {"BUILD_INITIAL_SETTLEMENT": "setup_settlement", "BUILD_INITIAL_ROAD": "setup_road"}


@lru_cache(maxsize=8)
def geometry(board):
    land = {(t.q, t.r): t for t in board.tiles}
    if len(land) != 19:
        raise ValueError("The installed network expects the classic board")
    touching = {}
    tiles = []
    for q in range(-3, 4):
        for r in range(max(-3, -3 - q), min(3, 3 - q) + 1):
            tile = land.get((q, r))
            tiles.append(
                {
                    "tile": (q, r),
                    "tCode": TERRAIN[tile.resource] if tile else "S",
                    "rNumber": tile.number or None if tile else None,
                }
            )
            for dx, dy in OFFSETS:
                touching.setdefault((2 * q + r + dx, 3 * r + dy), []).append((q, r))
    vertices = [tuple(sorted(touching[point])) for point in board.vertices]
    if any(len(vertex) != 3 for vertex in vertices):
        raise ValueError("A legal intersection must touch exactly three hexes")
    edges = [tuple(sorted((vertices[a], vertices[b]))) for a, b in board.edges]
    ports = [
        {"hCode": HARBOR[p.resource], "path": tuple(sorted(vertices[v] for v in p.vertices))}
        for p in board.ports
    ]
    desert = next(t for t in board.tiles if t.resource == "DESERT")
    initial = {"tiles": tiles, "harbors": ports, "robber": (desert.q, desert.r)}
    return initial, vertices, edges


def resource_estimates(view):
    beliefs = {b.player_id: b for b in view.beliefs}
    hands = []
    for player in view.players:
        if player.player_id == view.player_id:
            hands.append(view.hand)
            continue
        belief = beliefs.get(player.player_id)
        if belief is None:
            raise ValueError(
                f"The ordinary neural prior requires public resource beliefs for rival seat {player.player_id}"
            )
        hand = list(belief.lower)
        for _ in range(player.resource_count - sum(hand)):
            available = [i for i in range(5) if hand[i] < belief.upper[i]]
            choice = max(available, key=lambda i: belief.expected[i] - hand[i])
            hand[choice] += 1
        if sum(hand) != player.resource_count:
            raise ValueError("Resource estimate violates the observed hand size")
        hands.append(hand)
    return hands


def development_estimates(view):
    # Apportion the finite unobserved card types without consulting deck order.
    pool = [stock - own for stock, own in zip(view.rules.development_cards, view.development)]
    pool[0] -= sum(p.played_knights for p in view.players)
    available = pool.copy()
    hands = [[0] * len(pool) for _ in view.players]
    hands[view.player_id] = list(view.development)
    total = sum(pool)
    for offset in range(1, len(hands)):
        seat = (view.player_id + offset) % len(hands)
        count = view.players[seat].development_count
        for _ in range(count):
            legal = [i for i, n in enumerate(available) if n > 0]
            choice = max(legal, key=lambda i: count * pool[i] - total * hands[seat][i])
            hands[seat][choice] += 1
            available[choice] -= 1
    return hands


def legal_move(action, board, vertices, edges):
    kind = action.kind
    if kind in SIMPLE:
        return [SIMPLE[kind]]
    if kind in {"BUILD_SETTLEMENT", "BUILD_CITY"}:
        return [kind.lower(), vertices[action.target]]
    if kind == "BUILD_ROAD":
        return ["build_road", edges[action.target]]
    if kind == "MOVE_ROBBER":
        tile = board.tiles[action.target]
        return ["move_robber", {"hex": (tile.q, tile.r), "victim": action.partner}]
    if kind == "PLAY_MONOPOLY":
        return ["play_monopoly", NAMES[action.resource]]
    if kind == "PLAY_YEAR_OF_PLENTY":
        choices = [NAMES[r] for r in (action.resource, action.second_resource) if r]
        return ["play_year_of_plenty", sorted(choices)]
    if kind == "MARITIME_TRADE":
        return [
            "bank_trade",
            {
                "give": {NAMES[r]: n for r, n in zip(RESOURCES, action.give) if n},
                "get": {NAMES[r]: n for r, n in zip(RESOURCES, action.receive) if n},
            },
        ]
    raise ValueError(f"Unknown ordinary move {kind}")


def request(view, include_board):
    view = native_seat_order(view)
    if view.player_id != view.context.actor or view.player_id != view.context.turn_owner:
        raise ValueError("The prior must receive the ordinary acting player's observation")
    board, vertices, edges = geometry(view.board)
    legal = [legal_move(a, view.board, vertices, edges) for a in view.legal_actions]
    hands, developments = resource_estimates(view), development_estimates(view)
    players = []
    for p, resources, cards in zip(view.players, hands, developments, strict=True):
        players.append(
            {
                "seat": p.player_id,
                "hand_size": p.resource_count,
                "development_size": p.development_count,
                "hand": dict(zip(NAMES.values(), resources)),
                "development": {name.lower(): n for name, n in zip(DEVELOPMENT_CARDS, cards)},
                "played": {"knight": p.played_knights},
                "has_longest_road": bool(p.has_longest_road),
                "has_largest_army": bool(p.has_largest_army),
                "pieces_left": {
                    "roads": p.roads_left,
                    "settlements": p.settlements_left,
                    "cities": p.cities_left,
                },
            }
        )
    context = view.context
    if context.kind in SETUP:
        prompt = SETUP[context.kind]
    elif context.kind == "MOVE_ROBBER":
        prompt = "move_robber"
    elif context.free_roads:
        prompt = "road_building"
    elif context.kind == "PLAY_TURN":
        prompt = "main" if context.has_rolled else "roll"
    else:
        raise ValueError(f"Unexpected ordinary prompt {context.kind}")
    bank = view.bank
    if bank is None:
        bank = [max(0, 19 - sum(h[i] for h in hands)) for i in range(len(RESOURCES))]
    deck = view.development_cards_remaining
    if deck is None:
        if context.kind in SETUP:
            deck = sum(view.rules.development_cards)
        else:
            raise ValueError(
                "Ordinary neural inference requires the public development deck count "
                "(development_cards_remaining) on a post-opening observation."
            )
    tile = view.board.tiles[view.robber_tile]
    state = {
        "current": view.player_id,
        "on_turn": context.turn_owner,
        "prompt": prompt,
        "last_visible_roll": next(
            (e.count for e in reversed(view.events) if e.kind == "DICE_ROLL"), 0
        ),
        "has_rolled": bool(context.has_rolled),
        "has_played_dev": bool(context.has_played_development_card),
        "free_roads": context.free_roads,
        "robber": (tile.q, tile.r),
        "players": players,
        "bank": {
            **dict(zip(NAMES.values(), bank)),
            "development": deck,
        },
        "buildings": {
            "settlements": [[b.owner, vertices[b.vertex]] for b in view.buildings if b.level == 1],
            "cities": [[b.owner, vertices[b.vertex]] for b in view.buildings if b.level == 2],
            "roads": [[r.owner, edges[r.edge]] for r in view.roads],
        },
    }
    message = {"state": state, "legal": legal}
    if include_board:
        message["board"] = board
    return message
