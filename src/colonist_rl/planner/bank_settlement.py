"""Optional same-turn bank or port exchange to claim a contested settlement."""

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import Action, Observation
from ..settlement_sites import settlement_exclusion, settlement_site_distances
from .public_turn_planner import _context_supported

MODES = ("off", "selective", "forced")


class BankSettlement:
    def __init__(self, mode: str):
        self.mode = mode
        self.pending = None

    def choose(self, view: Observation, original: Action) -> Action:
        if not _context_supported(view):
            return original
        turn = view.context.turn_number
        if self.pending is not None:
            prior_turn, target = self.pending
            self.pending = None
            if prior_turn == turn:
                for action in view.legal_actions:
                    if action.kind == "BUILD_SETTLEMENT" and action.target == target:
                        return action

        selective = self.mode == "selective"
        if original.kind == "BUILD_SETTLEMENT" or (
            selective and original.kind not in ("END_TURN", "MARITIME_TRADE")
        ):
            return original
        cost = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]
        if all(h >= c for h, c in zip(view.hand, cost)):
            return original
        trades = [
            a
            for a in view.legal_actions
            if a.kind == "MARITIME_TRADE"
            and (selective or sum(a.give) == 4)
            and all(h - g + r >= c for h, g, r, c in zip(view.hand, a.give, a.receive, cost))
        ]
        if not trades or (
            selective and original.kind == "MARITIME_TRADE" and original not in trades
        ):
            return original

        excluded = settlement_exclusion(view.board, view.buildings)
        rivals = set()
        for player in view.players:
            if player.player_id != view.player_id:
                reach = settlement_site_distances(view, player.player_id, excluded)
                rivals.update(
                    site for site, distance in reach.items() if not selective or distance == 0
                )
        own = settlement_site_distances(view, view.player_id, excluded)
        contested = [
            site
            for site, distance in own.items()
            if distance == 0
            and (
                site in rivals
                or any(site in edge and rivals.intersection(edge) for edge in view.board.edges)
            )
        ]
        if not contested:
            return original

        def production(site):
            return sum(
                6 - abs(7 - tile.number)
                for tile, vertices in zip(view.board.tiles, view.board.tile_vertices)
                if tile.number and site in vertices
            )

        self.pending = (turn, max(contested, key=production))
        if selective:
            return min(trades, key=lambda a: (sum(a.give), a != original, repr(a)))
        return original if original in trades else trades[0]
