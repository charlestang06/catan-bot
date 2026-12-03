"""Seat-three first settlement with a limited city-site denial tie-break."""

from itertools import combinations

from colonist_rl.planner.opening_position_value import _PIPS, opening_slate, setup_stage


def ore_wheat_pips(board):
    """Return ore and wheat production per 36 rolls, one settlement per vertex."""
    ore = [0] * len(board.vertices)
    wheat = [0] * len(board.vertices)
    for tile, vertices in zip(board.tiles, board.tile_vertices, strict=True):
        if tile.resource not in ("ORE", "WHEAT") or not tile.number:
            continue
        pips = ore if tile.resource == "ORE" else wheat
        for site in vertices:
            pips[site] += int(_PIPS[tile.number])
    return ore, wheat


def _city_sixths(ore, wheat, first, second):
    # Six times the bottleneck flow min(ore / 3, wheat / 2), in integers.
    return min(2 * (ore[first] + ore[second]), 3 * (wheat[first] + wheat[second]))


def city_rate(board, first, second):
    ore, wheat = ore_wheat_pips(board)
    return _city_sixths(ore, wheat, first, second) / 6


def choose_first(view, incumbent):
    """Return recipe, selected challenger, and public diagnostics on a seat-three root."""
    if view.player_id != 2 or setup_stage(view) != 1 or len(view.buildings) != 2:
        raise ValueError("need the third player's first settlement menu")
    slate = opening_slate(view, incumbent)
    recipe = max(slate, key=lambda entry: entry.recipe_score)
    legal = sorted(action.target for action in view.legal_actions)
    neighbors = [set() for _ in view.board.vertices]
    for a, b in view.board.edges:
        neighbors[a].add(b)
        neighbors[b].add(a)
    ore, wheat = ore_wheat_pips(view.board)
    pairs = [
        (_city_sixths(ore, wheat, first, second), first, second)
        for first, second in combinations(legal, 2)
        if second not in neighbors[first]
    ]
    pairs.sort(key=lambda pair: (-pair[0], pair[1], pair[2]))
    metrics = {}
    for entry in slate:
        site = entry.action.target
        blocked = neighbors[site] | {site}
        available = ((rate, a, b) for rate, a, b in pairs if a not in blocked and b not in blocked)
        rate, first, second = next(available)
        metrics[site] = {
            "site": site,
            "recipe_score": entry.recipe_score,
            "own_recipe_cost": recipe.recipe_score - entry.recipe_score,
            "eligible": recipe.recipe_score - entry.recipe_score <= 2.0,
            "city_ceiling_sixths": rate,
            "city_ceiling": rate / 6,
            "maximizing_pair": (first, second),
        }
    base = metrics[recipe.action.target]
    winner = min(
        (entry for entry in slate if metrics[entry.action.target]["eligible"]),
        key=lambda entry: (
            metrics[entry.action.target]["city_ceiling_sixths"],
            -entry.recipe_score,
            entry.action is not recipe.action,
        ),
    )
    best = metrics[winner.action.target]
    advantage_sixths = base["city_ceiling_sixths"] - best["city_ceiling_sixths"]
    pick = winner if advantage_sixths >= 2 else recipe
    selected = metrics[pick.action.target]
    return recipe.action, pick.action, {
        "switch": pick.action is not recipe.action,
        "recipe": base,
        "nominee": selected,
        "best_in_band": best,
        "city_ceiling_reduction": (base["city_ceiling_sixths"] - selected["city_ceiling_sixths"]) / 6,
        "own_recipe_cost": selected["own_recipe_cost"],
        "candidates": list(metrics.values()),
    }
