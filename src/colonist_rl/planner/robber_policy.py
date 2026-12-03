"""Select robber moves using public production and build readiness."""

from math import exp

from ..contracts import RESOURCES, Action, Observation
from ..settlement_sites import settlement_exclusion, settlement_site_distances

ROAD = (1, 1, 0, 0, 0)
SETTLEMENT = (1, 1, 1, 1, 0)
CITY = (0, 0, 0, 2, 3)
DEVELOPMENT = (0, 0, 1, 1, 1)
RESOURCE_INDEX = {r: i for i, r in enumerate(RESOURCES)}
SELECTIVE_MARGINS = (0.10, 0.12)


def _plans(view, player, sites):
    seat = player.player_id
    plans = []
    if player.cities_left and any(b.owner == seat and b.level == 1 for b in view.buildings):
        plans.append((CITY, 1.0))
    if 0 in sites.values():
        plans.append((SETTLEMENT, 1.15))
    elif sites:
        plans.append((ROAD, 0.54 if player.victory_points <= 5 else 0.40))
    if player.roads_left and player.longest_road >= 4 and not player.has_longest_road:
        plans.append((ROAD, 0.44 if player.victory_points >= 7 else 0.26))
    # A new development card is future value, even with two played Knights.
    plans.append((DEVELOPMENT, 0.47 if player.played_knights >= 2 else 0.34))
    return plans


def _value(hand, plans):
    return max(
        weight * exp(-0.75 * sum(max(0, cost - count) for cost, count in zip(recipe, hand)))
        for recipe, weight in plans
    )


def _marginal(hand, plans, resource, change):
    updated = list(hand)
    updated[resource] = max(0, updated[resource] + change)
    before = _value(hand, plans)
    return change * (_value(updated, plans) - before)


def _threat(player):
    return exp(0.26 * player.victory_points + 0.035 * player.development_count)


def _expected_live_rolls(view, seat, players):
    """One pass through the table, ending after the target's next roll."""
    order = [p.player_id for p in view.players]
    origin = order.index(view.context.turn_owner)
    remaining = order[origin + 1 :] + order[: origin + 1]
    if not view.context.has_rolled:
        remaining.insert(0, order[origin])
    survival, rolls = 1.0, 0.0
    for roller in remaining:
        if roller != view.player_id:
            # Only a rough chance that a rival moves the robber before rolling.
            survival *= 1 - min(0.24, 0.06 * players[roller].development_count)
        rolls += survival
        if roller == seat:
            break
        survival *= 5 / 6
    return rolls


def score_robber_actions(view: Observation, threat_for=None, *, hand_samples_for=None):
    """Return pairs of original legal actions and modeled net utility."""
    me = view.player_id
    players = {p.player_id: p for p in view.players}
    beliefs = {b.player_id: b for b in view.beliefs}
    excluded = settlement_exclusion(view.board, view.buildings)
    marginal_gains, marginal_losses, hands, weighted_losses = {}, {}, {}, {}
    for seat, player in players.items():
        if seat == me:
            hand = view.hand
        elif seat in beliefs:
            hand = beliefs[seat].expected
        else:
            hand = (player.resource_count / 5,) * 5
        hands[seat] = hand
        plans = _plans(view, player, settlement_site_distances(view, seat, excluded))
        samples = (
            hand_samples_for(beliefs.get(seat), player.resource_count)
            if hand_samples_for is not None and seat != me
            else ()
        )
        if samples:
            n = sum(weight for _, weight in samples)
            marginal_gains[seat] = tuple(
                sum(weight * _marginal(candidate, plans, r, 1) for candidate, weight in samples) / n
                for r in range(5)
            )
            weighted_losses[seat] = (
                sum(
                    weight
                    * sum(
                        cards * _marginal(candidate, plans, r, -1)
                        for r, cards in enumerate(candidate)
                        if cards
                    )
                    for candidate, weight in samples
                )
                / n
            )
            continue
        marginal_gains[seat] = tuple(_marginal(hand, plans, r, 1) for r in range(5))
        marginal_losses[seat] = tuple(_marginal(hand, plans, r, -1) for r in range(5))

    threat_for = _threat if threat_for is None else threat_for
    threats = {seat: threat_for(p) for seat, p in players.items() if seat != me}
    max_threat = max(threats.values())
    denial = {seat: 0.70 * threat / max_threat for seat, threat in threats.items()}
    exposure = {seat: _expected_live_rolls(view, seat, players) for seat in players}
    buildings = {b.vertex: b for b in view.buildings}
    tile_scores = {}
    for tile, vertices in zip(view.board.tiles, view.board.tile_vertices):
        resource = RESOURCE_INDEX.get(tile.resource)
        utility = 0.0
        if tile.number and resource is not None:
            probability = (6 - abs(7 - tile.number)) / 36
            for vertex in vertices:
                if vertex not in buildings:
                    continue
                building = buildings[vertex]
                owner = building.owner
                weight = -1.35 if owner == me else denial[owner]
                utility += (
                    weight
                    * exposure[owner]
                    * probability
                    * building.level
                    * (0.14 + marginal_gains[owner][resource])
                )
        tile_scores[tile.id] = utility

    steal_scores = {None: 0.0}
    for seat, weight in denial.items():
        hand = hands[seat]
        count = sum(hand)
        if seat in weighted_losses and count:
            own_gain = sum(n * gain for n, gain in zip(hand, marginal_gains[me]))
            steal_scores[seat] = 0.22 + (own_gain + weight * weighted_losses[seat]) / count
            continue
        steal_scores[seat] = (
            0.22
            + sum(
                n * (gain + weight * loss)
                for n, gain, loss in zip(hand, marginal_gains[me], marginal_losses[seat])
            )
            / count
            if count
            else 0.0
        )
    return [
        (a, tile_scores[a.target] + steal_scores[a.partner])
        for a in view.legal_actions
        if a.kind == "MOVE_ROBBER"
    ]


def choose_robber_action(options, incumbent, margin, tile_margin):
    original_score = next(score for action, score in options if action is incumbent)
    selected, improvement = max(
        (
            (
                action,
                score - original_score - (tile_margin if action.target != incumbent.target else 0),
            )
            for action, score in options
        ),
        key=lambda option: option[1],
    )
    return selected if improvement >= margin else incumbent


def select_robber_move(view: Observation, incumbent: Action) -> Action:
    """Keep the incumbent behind a larger margin for changes to the blocked tile."""
    if incumbent.kind != "MOVE_ROBBER" or len(view.legal_actions) < 2:
        return incumbent
    return choose_robber_action(score_robber_actions(view), incumbent, *SELECTIVE_MARGINS)
