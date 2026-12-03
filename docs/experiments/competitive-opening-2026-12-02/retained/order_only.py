"""Retained seat-four recipe order variant for opening studies."""

from dataclasses import dataclass

from colonist_rl.planner.opening_position_value import setup_stage
from seat4_rank import score_orders


@dataclass(frozen=True)
class OrderedRecipeSetup:
    """Two exact recipe sites and their attached roads, in the preferred order."""

    sites: tuple[int, int]
    roads: tuple[int, int]

    def act(self, view, incumbent):
        if view.player_id != 3:
            return incumbent
        stage = setup_stage(view)
        if stage in (1, 2):
            target = self.sites[stage - 1]
        elif view.context.kind == "BUILD_INITIAL_ROAD":
            count = sum(b.owner == view.player_id for b in view.buildings)
            if count not in (1, 2):
                return incumbent
            target = self.roads[count - 1]
        else:
            return incumbent
        return next(a for a in view.legal_actions if a.target == target)


def order_recipe(root, recipe_sites, recipe_roads):
    """Pick which recipe site supplies the setup grant. Ties keep recipe order."""
    recipe = tuple(recipe_sites)
    reverse = recipe[::-1]
    scores = score_orders(root, (recipe, reverse), road_edges=recipe_roads)
    chosen = reverse if scores[reverse]["score"] > scores[recipe]["score"] else recipe
    return OrderedRecipeSetup(chosen, tuple(recipe_roads[site] for site in chosen))
