"""Experiment-only public price of a Knight that could change the Largest Army race."""

from collections import Counter
from dataclasses import asdict, dataclass
from random import Random

from colonist_rl.contracts import DEVELOPMENT_CARDS
from colonist_rl.incoming_trade_risk import possible_trade_hands
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.road_plan_value import ROLLS, board_production, maritime_ratios
from colonist_rl.planner.waiting_cost import (
    _CARD,
    _CITY,
    _SITE,
    _line,
    _Path,
    _pay,
    _Position,
    _production,
    price_waiting_cost,
)
from colonist_rl.settlement_sites import connected_settlement_sites

RUNS = 32
TURNS = 4
CUTOFF = 1 / 32


@dataclass(frozen=True)
class ArmyRacePrice:
    target: int
    buy_card: bool
    margin: float
    settle_value: float
    card_value: float
    evaluated: bool
    knight_probability: float
    original_knight_margin: float | None
    four_turn_knight_margin: float | None
    settlement_followup: str | None
    lines: dict


def army_holder(counts, incumbent, seat):
    """Called after a Knight. Three are necessary and an incumbent keeps a tie."""
    if counts[seat] >= 3 and all(counts[seat] > c for s, c in enumerate(counts) if s != seat):
        return seat
    return incumbent


def _unseen_cards(view):
    played = Counter(kind for _, kind in {(e.sequence, e.kind) for e in view.events})
    played["PLAY_KNIGHT"] = sum(p.played_knights for p in view.players)
    return [
        card
        for card, total, own in zip(
            DEVELOPMENT_CARDS, view.rules.development_cards, view.development, strict=True
        )
        for _ in range(total - own - played["PLAY_" + card])
    ]


class _Rivals:
    """Public income and immediately connected scoring pieces for each opposing seat."""

    def __init__(self, view, target):
        self.rivals = [p for p in view.players if p.player_id != view.player_id]
        self.options = {}
        self.income, _ = _production(view, target)[0]
        board = board_production(view.board)
        denial = {target, *board.edges_by_neighbor[target]}
        for p in self.rivals:
            seat = p.player_id
            buildings = [b for b in view.buildings if b.owner == seat]
            sites = connected_settlement_sites(view.board, view.buildings, view.roads, seat)
            sites = sorted(sites, key=lambda v: (v not in denial, -sum(board.pips[v]), v))
            cities = min(p.cities_left, sum(b.level == 1 for b in buildings))
            self.options[seat] = (
                possible_trade_hands(view, seat),
                cities,
                tuple(sites) if p.settlements_left else (),
                maritime_ratios(board.ports, (b.vertex for b in buildings)).tolist(),
            )
        self.denial = denial
        self.neighbors = board.edges_by_neighbor

    def scenario(self, deck, rng):
        # The focal player's hypothetical Knight has been removed from this pool.
        cards = list(deck)
        rng.shuffle(cards)
        points = [0] * 4
        hands, knights = {}, {}
        for p in self.rivals:
            seat = p.player_id
            held = cards[: p.development_count]
            del cards[: p.development_count]
            choices = self.options[seat][0]
            hands[seat] = rng.choice(choices)
            knights[seat] = held.count("KNIGHT")
            points[seat] = p.victory_points + held.count("VICTORY_POINT")
        return self, points, hands, knights, cards


class _RivalLine:
    def __init__(self, scenario):
        model, self.points, hands, knights, deck = scenario
        self.model = model
        self.hands = {seat: list(h) for seat, h in hands.items()}
        self.knights = knights.copy()
        self.deck = deck.copy()
        self.cities = {s: model.options[s][1] for s in hands}
        self.sites = {s: model.options[s][2] for s in hands}
        self.closed = set()

    def roll(self, number):
        for seat, hand in self.hands.items():
            for i, received in enumerate(self.model.income[seat, number]):
                hand[i] += int(received)

    def play(self, seat, focal_has_site, bank_supply):
        played = self.knights[seat] > 0
        if played:
            self.knights[seat] -= 1
        rates = self.model.options[seat][3]
        bank, hand = list(bank_supply), self.hands[seat]
        if self.cities[seat] and _pay(hand, bank, _CITY, rates):
            self.cities[seat] -= 1
            return played, 1, False
        blocked = self.closed | self.model.denial if focal_has_site else self.closed
        site = next((v for v in self.sites[seat] if v not in blocked), None)
        if site is not None and _pay(hand, bank, _SITE, rates):
            self.closed.update((site, *self.model.neighbors[site]))
            self.sites[seat] = ()
            return played, 1, site in self.model.denial
        if self.deck and _pay(hand, bank, _CARD, rates):
            face = self.deck.pop()
            self.knights[seat] += int(face == "KNIGHT")
            return played, int(face == "VICTORY_POINT"), False
        return played, 0, False


class _Focal(_Path):
    """Extend the published spending model through the first city and the exact site."""

    def __init__(self, position, mode):
        super().__init__(position, None if mode == "hold" else "KNIGHT", mode == "card")
        self.city_turn = None

    def spend_race(self, turn, deadline):
        p = self.p
        rates = p.new_rates if self.site else p.old_rates
        goal = _SITE if not self.site else (_CARD if self.card and self.bought is None else _CITY)
        self.play(turn, goal, rates)
        if not self.site and 4 * turn < deadline and _pay(self.hand, self.bank, _SITE, rates):
            self.site = True
            self.earned_vp += 1
            if p.cut and not self.road_award:
                self.road_award = True
                self.earned_vp += 2
            rates = p.new_rates
        if self.card and self.bought is None and _pay(self.hand, self.bank, _CARD, rates):
            self.bought = turn
        if (
            self.city_turn is None
            and p.city
            and (p.existing_city_site or self.site)
            and _pay(self.hand, self.bank, _CITY, rates)
        ):
            self.earned_vp += 1
            self.city_turn = turn


def _forecast_line(p, mode, rolls, scenario, deadline):
    me = p.view.player_id
    rival = _RivalLine(scenario)
    original = next((q.player_id for q in p.view.players if q.has_largest_army), None)
    incumbent = original
    counts = [0] * 4
    for q in p.view.players:
        counts[q.player_id] = q.played_knights
    branch = _Focal(p, mode)
    rival_points = list(rival.points)
    if original is not None and original != me:
        rival_points[original] -= 2
    winner = None
    utility = 0.0
    held = 0
    claimed = False
    first_claim = TURNS + 1
    finish_tick = 4 * TURNS + 1
    cap = p.view.rules.victory_points
    old_own = p.own.has_largest_army
    for tick in range(4 * TURNS + 1):
        seat = (tick + me) % 4
        if winner is None:
            if tick:
                if seat == me:
                    branch.before_own_roll(tick // 4)
                branch.roll(rolls[tick - 1])
                rival.roll(rolls[tick - 1])
            if seat == me:
                branch.spend_race(tick // 4, deadline)
                if branch.knights != counts[me]:
                    counts[me] = branch.knights
                    incumbent = army_holder(counts, incumbent, me)
                # The base path tracks a static award. Replace that credit by the real
                # current holder after every intervening opportunity to play a Knight.
                own = (
                    p.view.own_victory_points
                    + branch.earned_vp
                    - 2 * int(branch.army_award)
                    + 2 * int(incumbent == me)
                )
                if own >= cap:
                    winner = me
                if incumbent == me and not old_own:
                    claimed = True
                    first_claim = min(first_claim, tick // 4)
            else:
                knight, gain, deny = rival.play(seat, branch.site, p.view.rules.bank_resources)
                if knight:
                    counts[seat] += 1
                    incumbent = army_holder(counts, incumbent, seat)
                rival_points[seat] += gain
                if deny:
                    deadline = min(deadline, tick)
                if rival_points[seat] + 2 * int(incumbent == seat) >= cap:
                    winner = seat
            if winner is not None:
                finish_tick = tick
        if seat == me:
            competitive = own - max(
                rival_points[s] + 2 * int(incumbent == s) for s in range(4) if s != me
            )
            if winner is not None:
                competitive = cap if winner == me else -cap
            utility += competitive / (TURNS + 1)
            held += int(incumbent == me)
    rival_won = winner is not None and winner != me
    return (
        utility,
        claimed,
        held / (TURNS + 1),
        incumbent == me,
        branch.city_turn is not None,
        branch.site,
        winner == me,
        rival_won,
        first_claim,
        branch.city_turn if branch.city_turn is not None else TURNS + 1,
        finish_tick if rival_won else 4 * TURNS + 1,
    )


def price_army_race(view, target, base_price=None):
    base = price_waiting_cost(view, target) if base_price is None else base_price
    if base is None:
        return None
    base = base if isinstance(base, dict) else asdict(base)
    probability = base["draw_probabilities"].get("KNIGHT", 0)
    own = next(p for p in view.players if p.player_id == view.player_id)
    needed = max(3, *(p.played_knights + 1 for p in view.players if p.player_id != own.player_id))
    active = own.has_largest_army or own.played_knights + view.development[0] + 1 >= needed
    static, dynamic, follow = None, None, None
    lines = {}
    adjustment = 0.0
    if active and probability:
        engine = _Rivals(view, target)
        active = all(engine.options[p.player_id][0] for p in engine.rivals)
    if active and probability:
        p = _Position(view, target)
        cards = _unseen_cards(view)
        cards.remove("KNIGHT")
        rng = Random(313771)
        modes = ("card", "buy_later", "hold")
        names = (
            "utility",
            "claimed",
            "held_checkpoints",
            "held_at_end",
            "city",
            "site",
            "focal_finished",
            "rival_finished",
            "first_new_army_own_turn_capped_5",
            "first_city_own_turn_capped_5",
            "rival_finish_table_turn_capped_17",
        )
        totals = {mode: [0.0] * len(names) for mode in modes}
        for path, deadline in zip(ROLLS[:, : 4 * TURNS].tolist(), p.deadlines, strict=True):
            world = engine.scenario(cards, rng)
            for mode in modes:
                values = _forecast_line(p, mode, path, world, 17 if deadline == 9 else deadline)
                for i, value in enumerate(values):
                    totals[mode][i] += value / RUNS
        lines = {mode: dict(zip(names, values, strict=True)) for mode, values in totals.items()}
        follow = max(("buy_later", "hold"), key=lambda m: lines[m]["utility"])
        dynamic = lines["card"]["utility"] - lines[follow]["utility"]
        # Take the best settlement plan across scenarios before comparing first moves.
        static = base["card_type_values"]["KNIGHT"] - max(
            _line(p, face, False, use_port)[0]
            for face in (None, "KNIGHT")
            for use_port in ((False, True) if p.new_rates != p.old_rates else (True,))
        )
        adjustment = probability * (dynamic - static)
    card_value = base["card_value"] + adjustment
    margin = card_value - base["settle_value"]
    return ArmyRacePrice(
        target,
        margin > CUTOFF,
        margin,
        base["settle_value"],
        card_value,
        bool(lines),
        probability,
        static,
        dynamic,
        follow,
        lines,
    )


class ArmyRacePlanner(PlannerPolicy):
    def __init__(self):
        super().__init__(waiting_cost=True)

    def _price_settlement(self, view, site, prior_target):
        ordinary = super()._price_settlement(view, site, prior_target)
        record = self.waiting_cost_decision
        if record is None or record["price"] is None:
            return ordinary
        price = price_army_race(view, site.target, record["price"])
        selected = (
            next(a for a in view.legal_actions if a.kind == "BUY_DEVELOPMENT_CARD")
            if price.buy_card
            else site
        )
        record["army_price"] = asdict(price)
        record["selected"] = {"kind": selected.kind, "target": selected.target}
        self._priced_purchase = view, selected
        return selected
