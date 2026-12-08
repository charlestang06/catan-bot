"""Adapt versioned observer records to the four physical seats used by the weights."""

from dataclasses import replace

from ..contracts import Observation


def native_seat_order(view: Observation) -> Observation:
    """Keep native observations intact, and reorder equivalent serialized records by seat ID."""
    players = view.players
    if view.rules.player_count != 4 or len(players) != 4:
        raise ValueError("The neural policy requires four physical seats with IDs 0 through 3")
    if all(p.player_id == i for i, p in enumerate(players)):
        return view
    ordered = tuple(sorted(players, key=lambda p: p.player_id))
    if any(p.player_id != i for i, p in enumerate(ordered)):
        raise ValueError("The neural policy requires four physical seats with IDs 0 through 3")
    return replace(view, players=ordered)
