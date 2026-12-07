"""Run menu-only upstream Catanatron players on referee observations."""

from random import Random
from types import SimpleNamespace

from catanatron.models.actions import Action, ActionType
from catanatron.models.player import Color, RandomPlayer, SimplePlayer
from catanatron.players.weighted_random import WeightedRandomPlayer

_PLAYERS = {
    "catanatron-simple": SimplePlayer,
    "catanatron-random": RandomPlayer,
    "catanatron-weighted-random": WeightedRandomPlayer,
}
CATANATRON_PLAYERS = tuple(_PLAYERS)


class CatanatronMenuPlayer:
    """Give upstream only its legal menu and a private decision RNG."""

    def __init__(self, name, seat, seed):
        self.color = tuple(Color)[seat]
        self.player = _PLAYERS[name](self.color)
        self.game = SimpleNamespace(state=SimpleNamespace(random=Random(seed)))

    def act(self, view):
        actions = view.legal_actions
        # These source policies have no domestic-trade response behavior.
        for action in actions:
            if action.kind == "REJECT_TRADE":
                return action
        # The three players inspect only the action type and list position.
        # Keep the position as an opaque token for round-tripping the choice.
        menu = [
            Action(self.color, ActionType[action.kind], index)
            for index, action in enumerate(actions)
        ]
        selected = self.player.decide(self.game, menu)
        if selected not in menu:
            raise ValueError("Catanatron player selected a move outside its menu")
        return actions[selected.value]
