"""Actor-visible decisions and separately recorded, referee-settled transactions."""
from dataclasses import asdict
from contextvars import ContextVar

from .contracts import RESOURCES
from .planner.contested_sites import contests
from .settlement_sites import settlement_exclusion, settlement_site_distances

CONFIG = ContextVar("beginner_paper", default=None)
COSTS = ((1, 1, 0, 0, 0), (0, 0, 1, 1, 1), (0, 0, 0, 2, 3))


def tiles_at(board, vertex):
    return [tile for tile, corners in zip(board.tiles, board.tile_vertices) if vertex in corners]


def grant(tiles):
    return [sum(tile.resource == name for tile in tiles) for name in RESOURCES]


def payable(hand):
    return any(all(h >= c for h, c in zip(hand, recipe)) for recipe in COSTS)


def first_pick(view, stock):
    """Chance of a directly funded road, card or city on any of the 36 rolls."""
    home = next(b for b in view.buildings if b.owner == view.player_id)
    first = tiles_at(view.board, home.vertex)
    def score(action):
        second = tiles_at(view.board, action.target)
        hand = grant(second)
        total = 0
        for roll in range(2, 13):
            produced = grant([t for t in first + second if t.number == roll and t.id != view.robber_tile])
            total += (6 - abs(7-roll)) * payable([a+b for a,b in zip(hand, produced)])
        return total
    options = [(score(a), a) for a in view.legal_actions if a.kind == stock.kind]
    best = max(n for n, _ in options)
    return next((a for n,a in options if n == best and a == stock),
                min((a for n,a in options if n == best), key=lambda a:a.target))


class Recorder:
    def __init__(self, config):
        self.config = config
        self.setup = []
        self.moves = []
        self.deals = []
        self.board = None

    def choice(self, view, stock, focal):
        if not view.context.kind.startswith("BUILD_INITIAL"):
            return stock
        if self.board is None:
            self.board = asdict(view.board)
        turn = len(self.setup)
        chosen = stock
        alternate = None
        if focal and turn == 14:
            alternate = first_pick(view, stock).target
            if self.config.get("apply"):
                chosen = next(a for a in view.legal_actions if a.target == alternate)
        if focal and 6 <= turn <= 9 and self.config.get("four"):
            selected = self.config["four"].get(str(view.player_id))
            if selected:
                chosen = next(a for a in view.legal_actions if a.kind == stock.kind and a.target == selected[turn-6])
        self.setup.append([view.player_id, chosen.kind, chosen.target, stock.target, alternate])
        return chosen

    def before(self, view, action, focal):
        if view.context.kind.startswith("BUILD_INITIAL") or view.context.kind == "TRADE_RESPONSE":
            return
        owner = view.player_id
        row = dict(t=view.context.turn_number, a=owner, k=action.kind, vp=view.players[owner].victory_points)
        if action.target is not None:
            row["v"] = action.target
        if focal:
            row["h"] = list(view.hand)
            row["true_vp"] = view.own_victory_points
            sites = {b.vertex for b in view.buildings if b.owner == owner}
            row["ports"] = [p.resource or "any" for p in view.board.ports if sites.intersection(p.vertices)]
        if action.kind == "MOVE_ROBBER" and focal:
            row.update(victim=action.partner, options=[[a.target,a.partner] for a in view.legal_actions],
                       buildings=[[b.vertex,b.owner,b.level] for b in view.buildings],
                       scores=[p.victory_points for p in view.players])
        if action.kind == "END_TURN" and focal:
            reachable = settlement_site_distances(view, owner, settlement_exclusion(view.board,view.buildings))
            sites = {s for s,d in reachable.items() if d == 0} if view.players[owner].settlements_left else set()
            threats = {c.site: ("direct" if c.direct_threat else "one road") for c in contests(view, sites)}
            row["sites"] = [[s,threats.get(s,"farther")] for s in sorted(sites)]
        if action.kind == "MARITIME_TRADE":
            row.update(give=action.give,get=action.receive)
        if view.context.free_roads:
            row["free"] = True
        self.moves.append(row)

    def market(self, group):
        q, payment = group.quote, group.settlement
        self.deals.append(dict(t=q.turn,owner=q.proposer,id=q.quote_id,
                               give=q.give,get=q.receive,hand=group.owner_view.hand,
                               payment=[group.paid,payment.give,payment.receive] if payment else None,
                               ports=[p.resource or "any" for p in group.owner_view.board.ports
                                      if any(b.owner==q.proposer and b.vertex in p.vertices for b in group.owner_view.buildings)]))

    def data(self):
        return dict(board=self.board,setup=self.setup,moves=self.moves,deals=self.deals)
