"""Paired terminal rollouts from an acting player's public observation."""

import random
from collections import Counter, defaultdict
from functools import lru_cache
from math import exp

from catanatron.models.actions import generate_playable_actions
from catanatron.models.enums import ActionPrompt, ActionRecord
from catanatron.models.map import PORT_DIRECTION_TO_NODEREFS, CatanMap

from ..board import RulesConfig
from ..catanatron_topology import reconcile_road_award
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import DEVELOPMENT_CARDS, RESOURCES
from ..incoming_trade_risk import possible_trade_hands
from ..simulator import FourPlayerGame
from .public_turn_planner import _context_supported
from .road_plan_value import board_production

_CITY, _SITE, _BUY = "BUILD_CITY", "BUILD_SETTLEMENT", "BUY_DEVELOPMENT_CARD"
_RECIPES = tuple(PUBLIC_BUILD_COSTS[k] for k in (_CITY, _SITE, _BUY))
_STANDARD = RulesConfig.standard()
_SCHEDULE = (13725451, 54801773, 87902327, 93186499)
_PIECES = (
    ("ROADS_AVAILABLE", "roads_left"),
    ("SETTLEMENTS_AVAILABLE", "settlements_left"),
    ("CITIES_AVAILABLE", "cities_left"),
    ("LONGEST_ROAD_LENGTH", "longest_road"),
    ("PLAYED_KNIGHT", "played_knights"),
    ("HAS_ROAD", "has_longest_road"),
    ("HAS_ARMY", "has_largest_army"),
)


@lru_cache(maxsize=4)
def _template(board):
    """Construct an empty native board without requesting the live game's seed or state."""
    env = FourPlayerGame(corrected_topology=True)
    env.reset(0)
    bmap = env.game.state.board.map
    if len(bmap.land_tiles) != len(board.tiles):
        return None
    for native, public in zip(bmap.land_tiles.values(), board.tiles, strict=True):
        native.resource = None if public.resource == "DESERT" else public.resource
        native.number = public.number or None
    ports = {frozenset(p.vertices): p for p in board.ports}
    for port in bmap.ports_by_id.values():
        vertices = frozenset(
            env._node_to_vertex[port.nodes[n]] for n in PORT_DIRECTION_TO_NODEREFS[port.direction]
        )
        if vertices not in ports:
            return None
        port.resource = ports[vertices].resource
    env.game.state.board.map = CatanMap.from_tiles(bmap.tiles)
    env._make_board()
    return env if env.board == board else None


def _root(view):
    env = _template(view.board)
    if env is None:
        return None
    owner = next(p for p in view.players if p.player_id == view.player_id)
    if owner.resource_count != sum(view.hand) or owner.development_count != sum(view.development):
        return None
    game = env.game.copy()
    state, board = game.state, game.state.board
    board.robber_coordinate = env._tile_to_coordinate[view.robber_tile]
    for home in view.buildings:
        color, node = state.colors[home.owner], env._vertex_to_node[home.vertex]
        kind = "CITY" if home.level == 2 else "SETTLEMENT"
        board.buildings[node] = (color, kind)
        state.buildings_by_color[color][kind].append(node)
        board.board_buildable_ids.discard(node)
        for neighbor in board.buildable_subgraph.neighbors(node):
            board.board_buildable_ids.discard(neighbor)
    for road in view.roads:
        edge, color = env._id_to_edge[road.edge], state.colors[road.owner]
        board.roads[edge] = board.roads[edge[::-1]] = color
        state.buildings_by_color[color]["ROAD"].append(edge)
    board.road_color = next(
        (state.colors[p.player_id] for p in view.players if p.has_longest_road), None
    )
    board._rebuild_topology()
    for player in view.players:
        q = player.player_id
        if (
            board.road_lengths[state.colors[q]] != player.longest_road
            or (board.road_color == state.colors[q]) != player.has_longest_road
        ):
            return None
        pieces = state.buildings_by_color[state.colors[q]]
        if (
            player.roads_left + len(pieces["ROAD"]) != state.player_state[f"P{q}_ROADS_AVAILABLE"]
            or player.settlements_left + len(pieces["SETTLEMENT"])
            != state.player_state[f"P{q}_SETTLEMENTS_AVAILABLE"]
            or player.cities_left + len(pieces["CITY"])
            != state.player_state[f"P{q}_CITIES_AVAILABLE"]
        ):
            return None
        prefix = f"P{q}_"
        state.player_state[prefix + "VICTORY_POINTS"] = player.victory_points
        state.player_state[prefix + "ACTUAL_VICTORY_POINTS"] = player.victory_points
        for field, attr in _PIECES:
            state.player_state[prefix + field] = getattr(player, attr)
    q = view.player_id
    state.current_player_index = state.current_turn_index = q
    state.current_prompt = ActionPrompt.PLAY_TURN
    state.num_turns, state.is_initial_build_phase = view.context.turn_number, False
    state.player_state[f"P{q}_HAS_ROLLED"] = True
    state.player_state[f"P{q}_HAS_PLAYED_DEVELOPMENT_CARD_IN_TURN"] = (
        view.context.has_played_development_card
    )
    kinds = {a.kind for a in view.legal_actions}
    for name in DEVELOPMENT_CARDS:
        play = "PLAY_KNIGHT_CARD" if name == "KNIGHT" else "PLAY_" + name
        state.player_state[f"P{q}_{name}_OWNED_AT_START"] = play in kinds
    return env, game


def _resources(view, rng):
    pools = [
        (view.hand,) if q == view.player_id else possible_trade_hands(view, q) for q in range(4)
    ]
    if not all(pools):
        return None
    weights = []
    beliefs = {b.player_id: b for b in view.beliefs}
    for q, pool in enumerate(pools):
        b = beliefs.get(q)
        if q == view.player_id or b is None:
            weights.append(None)
        else:
            distances = [
                sum(
                    (n - m) ** 2 / (1 + v)
                    for n, m, v in zip(h, b.expected, b.variance, strict=True)
                )
                for h in pool
            ]
            nearest = min(distances)
            weights.append([exp(-0.5 * (x - nearest)) for x in distances])
    for _ in range(64):
        hands = [rng.choices(pool, weights=w)[0] for pool, w in zip(pools, weights, strict=True)]
        bank = tuple(s - sum(h[i] for h in hands) for i, s in enumerate(view.rules.bank_resources))
        if min(bank) >= 0 and (view.bank is None or bank == view.bank):
            return hands, bank
    return None


def _cards(view, rng):
    left = [
        n - held for n, held in zip(view.rules.development_cards, view.development, strict=True)
    ]
    left[0] -= sum(p.played_knights for p in view.players)
    events = {(e.sequence, e.kind) for e in view.events}
    for i, name in enumerate(DEVELOPMENT_CARDS[1:4], 1):
        left[i] -= sum(kind == "PLAY_" + name for _, kind in events)
    rivals = [p for p in view.players if p.player_id != view.player_id]
    missing = (
        sum(left) - sum(p.development_count for p in rivals) - view.development_cards_remaining
    )
    actions = [i for i in (1, 2, 3) for _ in range(max(0, left[i]))]
    if min(left) < 0 or not 0 <= missing <= len(actions):
        return None
    # Truncated event windows may omit played action cards. Neither a hidden VP nor
    # a public Knight can disappear this way.
    for i in rng.sample(actions, missing):
        left[i] -= 1
    deck = [card for card, n in zip(DEVELOPMENT_CARDS, left, strict=True) for _ in range(n)]
    for _ in range(24):
        rng.shuffle(deck)
        hands = {
            view.player_id: Counter(dict(zip(DEVELOPMENT_CARDS, view.development, strict=True)))
        }
        pos = 0
        for p in rivals:
            hands[p.player_id] = Counter(deck[pos : pos + p.development_count])
            pos += p.development_count
        if all(
            p.victory_points + hands[p.player_id]["VICTORY_POINT"] < view.rules.victory_points
            for p in rivals
        ):
            return hands, deck[pos:]
    return None


def _world(view, root, seed):
    env, base = root
    rng = random.Random(seed)
    material, cards = _resources(view, rng), _cards(view, rng)
    if material is None or cards is None:
        return None
    game = base.copy()
    state = game.state
    hands, bank = material
    held, deck = cards
    state.resource_freqdeck, state.development_listdeck = list(bank), deck
    for q in range(4):
        prefix = f"P{q}_"
        for resource, n in zip(RESOURCES, hands[q], strict=True):
            state.player_state[prefix + resource + "_IN_HAND"] = n
        for face in DEVELOPMENT_CARDS:
            state.player_state[prefix + face + "_IN_HAND"] = held[q][face]
            # Their previous turn has already ended; every sampled opposing
            # action card will be old enough to play on their next turn.
            if q != view.player_id and face != "VICTORY_POINT":
                state.player_state[prefix + face + "_OWNED_AT_START"] = held[q][face] > 0
        state.player_state[prefix + "ACTUAL_VICTORY_POINTS"] += held[q]["VICTORY_POINT"]
    game.playable_actions = generate_playable_actions(state)
    menu = {env._convert(a): a for a in game.playable_actions}
    if set(menu) != set(view.legal_actions):
        return None
    return game, menu


def _deficit(hand, cost):
    return sum(max(0, c - h) for c, h in zip(cost, hand, strict=True))


def _recipe_value(hand, recipes):
    return max(weight - 3 * _deficit(hand, cost) for cost, weight in recipes)


def _recipes(state, q):
    ps, board, color, prefix = state.player_state, state.board, state.colors[q], f"P{q}_"
    recipes = [(_RECIPES[2], 1.2)] if state.development_listdeck else []
    if ps[prefix + "CITIES_AVAILABLE"] and state.buildings_by_color[color]["SETTLEMENT"]:
        recipes.append((_RECIPES[0], 2.5))
    if ps[prefix + "SETTLEMENTS_AVAILABLE"] and board.buildable_node_ids(color):
        recipes.append((_RECIPES[1], 2.2))
    return recipes or [((1, 1, 0, 0, 0), 1)]


def _offer_after_roll(game):
    """Choose a one-for-one offer privately, then ask each recipient using its own hand."""
    state = game.state
    q = state.current_turn_index
    ps = state.player_state
    hand = [ps[f"P{q}_{r}_IN_HAND"] for r in RESOURCES]
    recipes = _recipes(state, q)
    best, offer = _recipe_value(hand, recipes), None
    for give, n in enumerate(hand):
        if n < 2:
            continue
        for receive, m in enumerate(hand):
            if n <= m + 1:
                continue
            after = hand.copy()
            after[give] -= 1
            after[receive] += 1
            value = _recipe_value(after, recipes)
            if value > best:
                best, offer = value, (give, receive)
    if offer is None:
        return False
    give, receive = offer
    for shift in (1, 2, 3):
        partner = (q + shift) % 4
        donor = [ps[f"P{partner}_{r}_IN_HAND"] for r in RESOURCES]
        if not donor[receive]:
            continue
        goals = _recipes(state, partner)
        current = _recipe_value(donor, goals)
        donor[receive] -= 1
        donor[give] += 1
        if _recipe_value(donor, goals) <= current:
            continue
        for seat, sign in ((q, 1), (partner, -1)):
            ps[f"P{seat}_{RESOURCES[give]}_IN_HAND"] -= sign
            ps[f"P{seat}_{RESOURCES[receive]}_IN_HAND"] += sign
        game.playable_actions = generate_playable_actions(state)
        return True
    return False


def _next_action(game):
    """Choose with the current seat's hand, legal alternatives, and public pieces and points."""
    actions, state = game.playable_actions, game.state
    if len(actions) == 1:
        return actions[0]
    q, board = state.current_player_index, state.board
    color, prefix = state.colors[q], f"P{q}_"
    ps = state.player_state
    hand = tuple(ps[prefix + r + "_IN_HAND"] for r in RESOURCES)
    if state.is_discarding:
        return max(actions, key=lambda a: hand[RESOURCES.index(a.value)])
    if state.current_prompt == ActionPrompt.MOVE_ROBBER:

        def robber(a):
            coord, victim = a.value
            tile = board.map.land_tiles[coord]
            total = 0.0
            for node in tile.nodes.values():
                if node in board.buildings:
                    owner, kind = board.buildings[node]
                    weight = (
                        -2.0
                        if owner == color
                        else 1 + ps[f"P{state.color_to_index[owner]}_VICTORY_POINTS"] / 8
                    )
                    total += weight * (2 if kind == "CITY" else 1)
            return total * (6 - abs(7 - tile.number) if tile.number else 0) + 2 * (
                victim is not None
            )

        return max(actions, key=robber)
    grouped = defaultdict(list)
    for a in actions:
        grouped[a.action_type.name].append(a)
    for kind in ("PLAY_KNIGHT_CARD", "ROLL", _CITY, _SITE):
        if kind in grouped:
            if kind in (_CITY, _SITE):
                return max(
                    grouped[kind], key=lambda a: sum(board.map.node_production[a.value].values())
                )
            return grouped[kind][0]
    recipes = _recipes(state, q)
    for kind in ("PLAY_YEAR_OF_PLENTY", "PLAY_MONOPOLY", "PLAY_ROAD_BUILDING"):
        if kind not in grouped:
            continue
        if kind == "PLAY_YEAR_OF_PLENTY":
            return max(
                grouped[kind],
                key=lambda a: _recipe_value(
                    tuple(n + a.value.count(r) for n, r in zip(hand, RESOURCES, strict=True)),
                    recipes,
                ),
            )
        if kind == "PLAY_MONOPOLY":
            production = Counter()
            for node, (owner, kind_at_node) in board.buildings.items():
                if owner != color:
                    for r, v in board.map.node_production[node].items():
                        production[r] += v * (2 if kind_at_node == "CITY" else 1)
            return max(grouped[kind], key=lambda a: production[a.value])
        return grouped[kind][0]
    if "MARITIME_TRADE" in grouped:

        def traded(a):
            return tuple(
                n - a.value[:-1].count(r) + (a.value[-1] == r)
                for n, r in zip(hand, RESOURCES, strict=True)
            )

        trade = max(grouped["MARITIME_TRADE"], key=lambda a: _recipe_value(traded(a), recipes))
        if _recipe_value(traded(trade), recipes) > _recipe_value(hand, recipes):
            return trade
    if _BUY in grouped:
        return grouped[_BUY][0]
    if "BUILD_ROAD" in grouped and (
        "END_TURN" not in grouped or not board.buildable_node_ids(color)
    ):

        def expansion(a):
            potential = 0.0
            for node in a.value:
                if node in board.board_buildable_ids:
                    potential = max(potential, sum(board.map.node_production[node].values()))
                for n in board.buildable_subgraph.neighbors(node):
                    if n in board.board_buildable_ids:
                        potential = max(
                            potential, 0.45 * sum(board.map.node_production[n].values())
                        )
            return potential

        return max(grouped["BUILD_ROAD"], key=expansion)
    return next(iter(grouped["END_TURN"]), None)


def _finish(world, action, future_seed, max_steps=480):
    base, menu = world
    game = base.copy()
    # Catanatron copies share an RNG by default. Each branch owns its own seeded
    # stream for thefts and shares turn-indexed dice regardless of divergent actions.
    game.random = game.state.random = random.Random(future_seed)
    rolls = random.Random(future_seed ^ 0xD1CE)
    chosen = menu[action]
    last_offer = game.state.num_turns
    for _ in range(max_steps):
        kind = chosen.action_type.name
        record = None
        if kind == "ROLL":
            record = ActionRecord(chosen, (rolls.randint(1, 6), rolls.randint(1, 6)))
        game.execute(chosen, action_record=record)
        if kind in ("BUILD_ROAD", _SITE):
            reconcile_road_award(game.state)
        turn = game.state.current_turn_index
        if game.state.player_state[f"P{turn}_ACTUAL_VICTORY_POINTS"] >= game.vps_to_win:
            return turn
        if (
            game.state.num_turns != last_offer
            and game.state.current_prompt == ActionPrompt.PLAY_TURN
            and not game.state.is_road_building
            and game.state.player_state[f"P{turn}_HAS_ROLLED"]
        ):
            last_offer = game.state.num_turns
            _offer_after_roll(game)
        chosen = _next_action(game)
        if chosen is None:
            return None
    return None


class RolloutChooser:
    """At most two distinct purchase decisions per seat and game, with four paired worlds each."""

    def __init__(self):
        self.last_turn = -100
        self.calls = 0
        self.last_result = None
        self._cached = None

    def choose(self, view, incumbent):
        if self._cached is not None:
            old, previous, result = self._cached
            if (
                old.context.version == view.context.version
                and incumbent == previous
                and old == view
            ):
                return next(a for a in view.legal_actions if a == result)
        if (
            self.calls >= 2
            or view.context.turn_number < self.last_turn + 8
            or view.rules != _STANDARD
            or len(view.players) != 4
            or not _context_supported(view)
            or view.development_cards_remaining is None
            or incumbent.kind not in (_CITY, _SITE, _BUY)
            or incumbent not in view.legal_actions
            or not 5 <= view.own_victory_points < 9
        ):
            return incumbent
        contenders = [
            a
            for a in view.legal_actions
            if a.kind in (_CITY, _SITE, _BUY) and a.kind != incumbent.kind
        ]
        if not contenders:
            return incumbent
        board = board_production(view.board)
        challenger = max(
            contenders,
            key=lambda a: (
                4
                if a.kind == _BUY
                else 3 + board.pips[a.target].sum() / 6 + 0.1 * (a.kind == _CITY)
            ),
        )
        self.calls += 1
        self.last_turn = view.context.turn_number
        self.last_result = Counter()
        root = _root(view)
        if root is None:
            self.last_result["uncertified_root"] += 1
            return incumbent
        change = 0
        for i, seed in enumerate(_SCHEDULE):
            world = _world(view, root, seed)
            if world is None:
                self.last_result["uncertified_world"] += 1
                return incumbent
            a = _finish(world, incumbent, seed ^ 0xC40CE)
            b = _finish(world, challenger, seed ^ 0xC40CE)
            if a is None or b is None:
                self.last_result["unfinished_pair"] += 1
                return incumbent
            self.last_result["completed_pairs"] += 1
            delta = int(b == view.player_id) - int(a == view.player_id)
            change += delta
            self.last_result["gained"] += max(0, delta)
            self.last_result["lost"] += max(0, -delta)
            threshold = 2 if self.last_result["lost"] else 1
            if change + len(_SCHEDULE) - i - 1 < threshold:
                break
        chosen = challenger if change >= threshold else incumbent
        self._cached = view, incumbent, chosen
        return chosen
