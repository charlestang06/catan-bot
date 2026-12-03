"""Exact shared-prefix rollout; fork a complete game only when named offers differ."""
import copy
import hashlib
from collections import Counter, defaultdict
from dataclasses import asdict
from time import perf_counter_ns
import sys

import reference
from freeze import STUDY
sys.path.insert(0, str(STUDY))
from candidate import make_policy, ranked_offers
from forecast import probabilities_from_prefix
from learned_trade import HumanChoiceRanker, LearnedFallbackPolicy
from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.goal_trade import propose_goal_trade
from colonist_rl.simulator import corrected_game
from continuations import Chance, canonical_offer, check_choice, encode, layout_hash, offer_window, opponent_class, seed

PAID = reference.parent.PAID
NAMED = ("learned", "full", "terms", "prior")
PAIRS = (("full", "learned"), ("full", "terms"), ("full", "prior"), ("terms", "prior"))
MEASURES = ("won", "winner", "turns", "trace", "offers", "latencies")
OBS = observation_to_dict


def terms(o):
    return (o.recipient, o.give, o.receive) if o else None


def offer_dict(o):
    return {"recipient": o.recipient, "give": o.give, "receive": o.receive}


def pair_key(left, right):
    return f"{left}_minus_{right}"


class Table:
    def __init__(self, board, slot, names):
        self.board, self.slot, self.seat = board, slot, slot["seat"]
        self.env = corrected_game(cache_observations=True)
        view = self.env.reset(board)
        assert layout_hash(view.board) == reference.BOARDS["boards"][str(board)]["layout"]
        self.tape = Chance(self.env, slot["chance"])
        self.active = {name: make_policy(name) for name in names}
        self.ordinary = {self.seat: PlannerPolicy()}
        self.responses = {}
        self.specialists = set()
        for offset, role in enumerate(slot["clockwise"], 1):
            other = (self.seat + offset) % 4
            if role == "planner":
                self.ordinary[other] = self.responses[other] = PlannerPolicy()
            else:
                self.ordinary[other] = opponent_class()(role)
                self.responses[other] = HeuristicPolicy()
                self.specialists.add(other)
        self.original = LearnedFallbackPolicy(HumanChoiceRanker.load())
        self.seen = set()
        self.seeds = Counter()
        self.history = hashlib.sha256()
        self.setup = []
        self.offers = []
        self.eligible = 0
        self.covered = 0
        self.active_tracker_time = {name: 0 for name in names}
        self.latencies = {name: [] for name in names}
        self.waiting = None
        self.pending = None

    def fork(self):
        # Hash objects have their own copy operation. deepcopy preserves internal
        # aliases of simulator tables and copies all referee RNG and policy state.
        return copy.deepcopy(self, {id(self.history): self.history.copy()})

    def focal_window(self, view):
        normal = self.ordinary[self.seat]
        self.original._finisher = normal._finisher
        self.eligible += 1
        by_name = {}
        for name, policy in self.active.items():
            assert type(policy).act is PlannerPolicy.act
            # Only the active ordinary v5 decision mutates this state. propose()
            # reads the carried finish proof for the exact same actor history.
            policy._finisher = normal._finisher
            start = perf_counter_ns()
            offer = policy.propose(view)
            self.latencies[name].append((perf_counter_ns() - start)/1e6)
            by_name[name] = check_choice(view, offer) if offer else None
        prefix = next(iter(self.active.values())).forecast_tracker.prefix(view)
        self.covered += prefix is not None
        incumbent = PlannerPolicy.propose(normal, view)
        native = by_name.get("learned") if "learned" in by_name else self.original.propose(view)
        for offer in by_name.values():
            assert bool(offer) == bool(native), "changed frozen fallback dispatch"
            if incumbent:
                assert terms(offer) == terms(incumbent), "changed a protected offer"
        return by_name, incumbent, prefix

    def dispatch(self, view, offer, incumbent=None, prefix=None):
        if offer is None:
            return
        actor, turn = view.player_id, view.context.turn_number
        if actor == self.seat:
            extra = incumbent is None
            before = sorted({a.kind for a in view.legal_actions} & PAID)
            record = dict(turn=turn, **offer_dict(offer), extra=extra, paid_before=before,
                          accepted=False, first_spend=None, first_spend_target=None,
                          first_observed_build=None, newly_legal=[], trace_before=self.history.hexdigest())
            if extra:
                price = [(offer.give, offer.receive)]
                record["prefix_known"] = prefix is not None
                record["predictions"] = {mode: probabilities_from_prefix(price, mode, prefix)[0].tolist()
                                         for mode in ("history", "terms", "prior")}
            self.offers.append(record)
            self.pending = len(self.offers) - 1
        self.history.update(encode([turn, actor, "offer", offer.recipient, offer.give, offer.receive]))
        self.env.offer_trade(canonical_offer(self.env, offer))

    def play_action(self, view):
        actor, turn = view.player_id, view.context.turn_number
        who = self.ordinary[actor] if actor == self.seat or view.context.offer is None else self.responses[actor]
        if isinstance(who, HeuristicPolicy):
            index = (turn, actor, view.context.kind)
            who.rng.seed(seed(self.slot["chance"], "policy", *index, self.seeds[index]))
            self.seeds[index] += 1
        a = check_choice(view, who.act(view))
        if view.context.kind in ("BUILD_INITIAL_ROAD", "BUILD_INITIAL_SETTLEMENT"):
            self.setup.append([actor, a.kind, a.target])
        if self.waiting is not None:
            record = self.offers[self.waiting]
            if record["turn"] != turn:
                self.waiting = None
            elif actor == self.seat and a.kind in PAID:
                # Free roads count in championship labels, but only normal
                # purchases count in the paid, newly funded conversion metric.
                if record["first_observed_build"] is None:
                    record["first_observed_build"] = a.kind
                if not view.context.free_roads:
                    record["first_spend"], record["first_spend_target"] = a.kind, a.target
                    self.waiting = None
        self.history.update(encode([turn, actor, "act", asdict(a)]))
        result = self.tape.step(self.env, view, a)
        if self.pending is not None:
            record = self.offers[self.pending]
            assert view.context.offer and actor == record["recipient"]
            assert a.kind in ("ACCEPT_TRADE", "REJECT_TRADE")
            record["accepted"] = a.kind == "ACCEPT_TRADE"
            if record["accepted"]:
                after = result.observation
                assert after.player_id == self.seat and after.context.turn_number == turn
                record["newly_legal"] = sorted(({a.kind for a in after.legal_actions} & PAID) - set(record["paid_before"]))
                self.waiting = self.pending
            self.pending = None
        return result

    def terminal(self, result, turn):
        assert result.terminated and not result.truncated and result.winner is not None
        assert len(self.setup) == 16 and self.tape.rolls
        common = dict(won=result.winner == self.seat, winner=result.winner, turns=turn,
                      trace=self.history.hexdigest(), offers=self.offers, setup=self.setup,
                      rolls=self.tape.rolls, eligible=self.eligible, covered=self.covered)
        return {name: {**common, "latencies": self.latencies[name],
                       "tracker_total_ms": self.active_tracker_time[name]/1e6}
                for name in self.active}


def explain(table, view, by_name, prefix, changes):
    for left, right in PAIRS:
        if left not in by_name or right not in by_name or terms(by_name[left]) == terms(by_name[right]):
            continue
        key = pair_key(left, right)
        assert key not in changes and by_name[left] and by_name[right]
        record = {"turn": view.context.turn_number, "trace": table.history.hexdigest(), "prefix": prefix,
                  "offers": {n: offer_dict(by_name[n]) for n in (left, right)}}
        # Save the full view, safe menu hash and competing scores on every first
        # panel board and the first seat of every 32nd confirmation board.
        if table.board < 198966000 or (table.board % 32 == 198966000 % 32 and table.seat == 0):
            record["observation"] = OBS(view)
            record["ranks"] = {}
            menus = []
            for name in (left, right):
                rows = ranked_offers(view, name, tracker=table.active[name].forecast_tracker, diagnostics=True)
                assert terms(rows[0]["offer"]) == terms(by_name[name])
                menus.append(sorted(terms(row["offer"]) for row in rows))
                record["ranks"][name] = [dict(rank=i, **{k:v for k,v in row.items() if k!="offer"},
                                               offer=offer_dict(row["offer"]))
                                          for i, row in enumerate(rows, 1)
                                          if terms(row["offer"]) in (terms(by_name[left]), terms(by_name[right]))]
            assert menus[0] == menus[1]
            record["safe_menu_count"] = len(menus[0])
            record["safe_menu_sha256"] = hashlib.sha256(encode(menus[0])).hexdigest()
        changes[key] = record


def play(table, changes, v5, first_v5):
    while True:
        view = table.env.observe()
        actor, turn = view.player_id, view.context.turn_number
        if actor == table.seat:
            for name, policy in table.active.items():
                start = perf_counter_ns()
                policy.forecast_tracker.observe(view)
                table.active_tracker_time[name] += perf_counter_ns() - start
        if offer_window(view) and (turn, actor) not in table.seen:
            table.seen.add((turn, actor))
            if actor != table.seat:
                offer = (propose_goal_trade(view) if actor in table.specialists
                         else table.ordinary[actor].propose(view))
                if offer:
                    table.dispatch(view, check_choice(view, offer))
                    continue
            else:
                offers, incumbent, prefix = table.focal_window(view)
                for name, offer in offers.items():
                    if name not in first_v5:
                        assert table.history.hexdigest() == v5["windows"][str(turn)]
                        if offer and incumbent is None:
                            first_v5[name] = {"turn": turn, "trace": table.history.hexdigest(),
                                              "offer": offer_dict(offer)}
                groups = defaultdict(list)
                for name, offer in offers.items():
                    groups[terms(offer)].append(name)
                if len(groups) > 1:
                    explain(table, view, offers, prefix, changes)
                    result = {}
                    for index, names in enumerate(groups.values(), 1):
                        child = table if index == len(groups) else table.fork()
                        child.active = {name: child.active[name] for name in names}
                        chosen = offers[names[0]]
                        assert chosen is not None and incumbent is None
                        child.dispatch(child.env.observe(), chosen, incumbent, prefix)
                        result.update(play(child, changes, v5, first_v5))
                    return result
                chosen = next(iter(offers.values()))
                if chosen:
                    table.dispatch(view, chosen, incumbent, prefix)
                    continue
        result = table.play_action(view)
        if result.terminated or result.truncated:
            return table.terminal(result, turn)


def run_case(board, slot, names, v5):
    changes, first = {}, {}
    runs = play(Table(board, slot, names), changes, v5, first)
    for name, run in runs.items():
        assert run["setup"] == v5["setup"]
        n = min(len(run["rolls"]), len(v5["rolls"]))
        assert n and [list(x) for x in run["rolls"][:n]] == v5["rolls"][:n]
        if name not in first:
            assert run["winner"] == v5["winner"] and run["trace"] == v5["trace"]
    for left, right in PAIRS:
        if left in runs and right in runs and pair_key(left, right) not in changes:
            assert runs[left]["trace"] == runs[right]["trace"] and runs[left]["winner"] == runs[right]["winner"]
    runs["v5"] = v5
    metrics = {name: {k: r[k] for k in (*MEASURES, "eligible", "covered", "tracker_total_ms") if k in r}
               for name, r in runs.items()}
    return dict(board=board, seat=slot["seat"], chance=slot["chance"], clockwise=slot["clockwise"],
                layout=reference.BOARDS["boards"][str(board)]["layout"], first_changes=changes,
                first_vs_v5=first, setup=v5["setup"], arms=metrics)
