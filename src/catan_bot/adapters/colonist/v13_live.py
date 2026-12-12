"""Run the Compact256 engine and V13 buyer against attached Colonist views."""

import json
import logging
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, replace
from importlib import import_module, util
from itertools import combinations_with_replacement
from os import environ
from pathlib import Path
from random import Random
from shlex import join
from statistics import pvariance
from tempfile import TemporaryFile

from ...contracts import DEVELOPMENT_CARDS, ZERO, Action, TradeOffer, resource_vector
from ...dynamic_market import QuoteRequest
from ...planner.immediate_turn_win import immediate_win_action, largest_army_build_finish
from ...planner.road_building_finish import find_road_building_finish
from ...planner.turn_win_search import find_year_of_plenty_finish, search_turn_win
from ..compact256_runtime import worker_command_with_visits
from ..errors import PerceptionError
from ..observation_io import observation_to_dict
from .hand_memory import OpponentHandMemory
from .offer_worker import live_offer_worker
from .open_seat import (
    RESOURCE_NAMES,
    OpenSeatBoard,
    OpenSeatInventoryError,
    cards,
    discard_menu,
    open_seat_state,
    public_hand_sample,
)

_LOG = logging.getLogger(__name__)
_LIVE_VISITS = 2048
_LIVE_INFERENCE_THREADS = 4
_LIVE_WORKER_NAME = f"lanzenbrecher-ismcts-fair-{_LIVE_VISITS}it-b16-serial"
_REBUILT_VALUE_SERVICE = "705b3e642588a26f783af9fa8a50005708fc021badcf7fb22dd14cbb791bb375"


def _offer(owner, seats, give, receive):
    return {"from": owner, "to": sorted(seats), "give": cards(give), "get": cards(receive), "answers": {}}


def _repeat_ask_exclusions(view, history):
    """Allow one offer asking for two cards in exchange for one per material position."""
    if not any(sum(pay) == 1 and sum(get) == 2 for _, pay, get in history.attempted):
        return ()
    # TurnLedger scopes attempts to the unchanged hand, board and economy.
    # Exclude only funded, disjoint terms. Let native rank all other prices
    # and the physical moves in the same search, including prepared searches.
    indices = range(len(view.hand))
    return tuple(
        (resource_vector(int(i == payment) for i in indices),
         resource_vector(pair.count(i) for i in indices))
        for payment, held in enumerate(view.hand) if held
        for pair in combinations_with_replacement(indices, 2) if payment not in pair
    )


class LiveV13:
    def __init__(self, seat, compact, review, package, bridge, cleanup, *, exact_offers=False, version="v13"):
        if version not in ("v13", "v13.1"):
            raise ValueError(f"unknown live version {version!r}")
        self.version = version
        self.seat = seat
        self.compact = compact
        self.package = package
        self.exact_offers = exact_offers
        self.bridge = bridge
        self.protocol = compact.upstream_driver(bridge)
        self.cleanup = cleanup
        self.review = review
        self.worker = None
        self.worker_ready = False
        self.board = None
        self.sequence = 0
        self.game_id = f"colonist-live-{seat}"
        self.ordinary = None
        self.seats = None
        self.buyer_reviews = Counter()
        self.worker_log = None
        self.decision_audit = None
        self.replay_audit = None
        self.replay_identity = {}
        self.hand_memory = OpponentHandMemory()
        self.trade_searches = []
        self.background_executor = None
        self.background_policy = None
        self.background_cleanup = None
        self.background_sequence = 0
        self.panel_search = None

    def observe_hand_evidence(self, view, events, offers, ids, *, continuous):
        before = self.hand_memory.floors.copy()
        self.hand_memory.observe(view, events, offers, ids, continuous=continuous)
        if self.hand_memory.floors != before:
            self.ordinary = None

    def _required_hands(self, view, required):
        """Use remembered evidence only when it fits the current stock and funding."""
        if not self.hand_memory.floors or view.bank is None:
            return required
        rivals = tuple(player for player in view.players if player.player_id != view.player_id)
        merged = {
            player.player_id: tuple(map(
                max,
                required.get(player.player_id, ZERO),
                self.hand_memory.floors.get(player.player_id, ZERO),
            ))
            for player in rivals
        }
        if any(sum(merged[player.player_id]) > player.resource_count for player in rivals):
            return required
        needed = tuple(map(sum, zip(*merged.values(), strict=True)))
        if any(n > 19 - stock - own for n, stock, own in zip(needed, view.bank, view.hand, strict=True)):
            return required
        return merged

    def _ordered_view(self, view):
        if self.seats is None:
            occupancy = Counter(piece.owner for piece in view.buildings)
            others = [seat for seat in range(4) if seat != self.seat]
            rank = self.seat
            if view.context.kind.startswith("BUILD_INITIAL"):
                initial_road = view.context.kind == "BUILD_INITIAL_ROAD"
                placements = occupancy[self.seat] - initial_road
                before = [seat for seat in others if occupancy[seat] > 0]
                if placements == 1:
                    before = [seat for seat in others if occupancy[seat] == 1]
                rank = len(before)
                others = before + [seat for seat in others if seat not in before]
            others.insert(rank, self.seat)
            self.seats = {seat: index for index, seat in enumerate(others)}
        seats = self.seats
        return replace(
            view,
            player_id=seats[view.player_id],
            context=replace(
                view.context, actor=seats[view.context.actor], turn_owner=seats[view.context.turn_owner]
            ),
            players=tuple(replace(player, player_id=seats[player.player_id]) for player in view.players),
            buildings=tuple(replace(piece, owner=seats[piece.owner]) for piece in view.buildings),
            roads=tuple(replace(road, owner=seats[road.owner]) for road in view.roads),
            events=tuple(
                replace(event, actor=seats.get(event.actor), recipient=seats.get(event.recipient))
                for event in view.events
            ),
        )

    def _send(self, request, *, version=None):
        if self.replay_audit is not None:
            self.replay_audit("native_request", {
                "version": version, "browser_to_native_seat": self.seats, "payload": request,
            })
        self.worker.send(request)

    def _receive(self, timeout):
        try:
            response = self.worker.receive(timeout)
            if self.replay_audit is not None:
                self.replay_audit("native_reply", {"payload": response})
            return response
        except self.protocol.AgentFailure as error:
            raise PerceptionError(f"Compact256 worker failed: {error}") from error

    def warm_worker(self, *, timeout=None):
        """Verify the worker handshake before waiting for a board."""
        if self.worker is not None:
            return
        self.worker_log = self.cleanup.enter_context(
            TemporaryFile(mode="w+t", encoding="utf-8")  # noqa: SIM115
        )
        command = join(worker_command_with_visits(
            self.package, visits=_LIVE_VISITS, threads=_LIVE_INFERENCE_THREADS,
        ))
        agent_type = self.protocol.OpenSeatAgent
        if timeout is not None:
            class PreviewAgent(agent_type):
                def receive(self, seconds):
                    return super().receive(min(seconds, timeout))

            agent_type = PreviewAgent
        try:
            worker = agent_type(command, self.worker_log)
        except self.protocol.AgentFailure as error:
            self.worker_log.seek(0)
            details = self.worker_log.read(2048).strip()
            message = f"Compact256 could not start: {error}"
            raise PerceptionError(f"{message}\n{details}" if details else message) from error
        self.cleanup.callback(worker.close, wait=3)
        if (worker.name, worker.needs, worker.observe) != (_LIVE_WORKER_NAME, "truth", True):
            raise PerceptionError(f"Compact256 did not start with the requested {_LIVE_VISITS}-visit budget")
        self.worker = worker

    def warm_workers(self):
        self.warm_worker()
        self._background_queue().submit(self._warm_background)

    def _background_queue(self):
        if self.background_executor is None:
            self.background_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="colonist-search")
            self.cleanup.callback(self._close_background)
        return self.background_executor

    def _close_background(self):
        self.background_executor.shutdown(wait=True, cancel_futures=True)
        self._discard_background()

    def _discard_background(self):
        if self.background_cleanup is not None:
            self.background_cleanup.close()
        self.background_cleanup = None
        self.background_policy = None

    def _warm_background(self):
        if self.background_policy is None:
            with ExitStack() as startup:
                policy = LiveV13(
                    self.seat, self.compact, None, self.package, self.bridge, startup,
                    exact_offers=self.exact_offers, version=self.version,
                )
                policy.warm_worker(timeout=5)
                self.background_cleanup = policy.cleanup = startup.pop_all()
                self.background_policy = policy
        return self.background_policy

    def _request(self, view, legal, *, offer=None, picking=False, required=None, trades=None, timeout=None):
        if self.board is None:
            self.board = OpenSeatBoard(view.board)
        required = self._required_hands(view, required or {})
        view = self._ordered_view(view)
        seats = self.seats
        seat = seats[self.seat]
        if offer is not None:
            offer = {
                **offer, "from": seats[offer["from"]], "to": sorted(seats[s] for s in offer["to"]),
                **{key: {str(seats[int(s)]): value for s, value in offer[key].items()}
                   for key in ("answers", "counters") if key in offer},
            }
        if trades and "offer" in trades:
            terms = trades["offer"]
            native_terms = {**terms, "to": sorted(seats[s] for s in terms["to"])}
            if "attempted" in terms:
                native_terms["attempted"] = [
                    ["offer", {**price, "to": [seats[s] for s in price["to"]]}]
                    for price in terms["attempted"]
                ]
            trades = {**trades, "offer": native_terms}
        state = open_seat_state(
            view, self.board, seed=917406, offer=offer, picking=picking,
            required={seats[s]: hand for s, hand in required.items()},
        )
        menu = []
        for move in legal:
            if move[0] in ("move_robber", "confirm"):
                field = "victim" if move[0] == "move_robber" else "partner"
                identity = move[1][field]
                move = [move[0], {**move[1], field: None if identity is None else seats[identity]}]
            menu.append(move)
        self.warm_worker(timeout=timeout)
        if not self.worker_ready:
            self._send({
                "type": "before", "game_id": self.game_id, "seat": seat, "players": 4,
                "seed": 917406, "board": self.board.wire(view.robber_tile), "state": state,
                "ruleset": {"preset": "catanatron", "player_trading": "rulebook",
                            "offer_limit": 3, "counteroffers": True},
                "budget": {
                    "decide_ms": self.compact.DECIDE_MS, "game_ms": None,
                    "threads": _LIVE_INFERENCE_THREADS, "gpu": True,
                },
            }, version=view.context.version)
            if self._receive(60 if timeout is None else timeout) != {"type": "ready", "game_id": self.game_id}:
                raise PerceptionError("Compact256 could not initialize the visible Classic board")
            self.worker_ready = True
        request = {
            "type": "decide", "game_id": self.game_id, "seat": seat, "n": self.sequence,
            "legal": menu, "state": state,
        }
        if trades:
            request["trades"] = trades
        audit = getattr(self, "decision_audit", None)
        if audit is not None:
            audit("native_menu", {
                "version": view.context.version, "sequence": self.sequence,
                "native_actions": menu, "trade_options": trades, "offer": offer,
                "browser_to_native_seat": seats,
            })
        self._send(request, version=view.context.version)
        reply = self._receive(self.compact.DECIDE_MS / 1000 if timeout is None else timeout)
        if (reply.get("type"), reply.get("game_id"), reply.get("n")) != ("decide", self.game_id, self.sequence):
            raise PerceptionError(f"Compact256 could not decide: {reply.get('message', reply)}")
        move = reply.get("action")
        if audit is not None:
            audit("native_selected", {
                "version": view.context.version, "sequence": self.sequence, "selected": move,
            })
        self.sequence += 1
        if move in menu:
            return legal[menu.index(move)]
        if not (
            isinstance(move, list) and len(move) == 2 and move[0] in (trades or {})
        ):
            raise PerceptionError("Compact256 selected an action outside the visible menu")
        if move[0] == "offer":
            public = {v: k for k, v in seats.items()}
            move = ["offer", {**move[1], "to": [public[s] for s in move[1]["to"]]}]
        return move

    def _menu(self, view):
        if self.board is None:
            self.board = OpenSeatBoard(view.board)
        return [self.board.move(action) for action in view.legal_actions]

    @staticmethod
    def _winning_route(view):
        action = immediate_win_action(view)
        if action is not None:
            return (action,)
        army_finish = largest_army_build_finish(view)
        if army_finish is not None:
            return army_finish
        road_finish = find_road_building_finish(view)
        if road_finish is not None:
            return road_finish
        if not 1 <= view.rules.victory_points - view.own_victory_points <= 3 or not view.context.has_rolled:
            return None

        # A live maritime menu can contain controls based on an estimated
        # bank. Admit only receipts the visible card totals can guarantee.
        rival_cards = sum(player.resource_count for player in view.players if player.player_id != view.player_id)
        guaranteed = tuple(
            max(0, supply - held - rival_cards)
            for supply, held in zip(view.rules.bank_resources, view.hand, strict=True)
        )
        if view.bank_lower_bound is not None:
            guaranteed = tuple(map(max, zip(guaranteed, view.bank_lower_bound, strict=True)))
        legal = tuple(
            action for action in view.legal_actions
            if action.kind != "MARITIME_TRADE"
            or all(need <= stock for need, stock in zip(action.receive, guaranteed, strict=True))
        )
        planning_view = replace(view, bank=None, legal_actions=legal)
        proof = search_turn_win(planning_view).proof
        return proof.route if proof is not None else find_year_of_plenty_finish(planning_view)

    def act(self, view):
        if len(view.legal_actions) == 1:
            return view.legal_actions[0]
        if view.context.offer is not None:
            return self.reply_to_offer(view, allow_counter=False)
        finish = self._winning_route(view)
        if finish:
            if self.replay_audit is not None:
                self.replay_audit("proven_finish", {
                    "version": view.context.version, "route": tuple(map(asdict, finish)),
                })
            return finish[0]
        native = self._ordinary_action(view)
        return self._refine_action(view, native)

    def _refine_action(self, view, native):
        if self.version == "v13" or view.context.kind not in (
            "BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD", "PLAY_TURN",
        ):
            return native
        from ...v13_1.opening import choose_opening
        from ...v13_1.play import choose_play

        choose = choose_play if view.context.kind == "PLAY_TURN" else choose_opening
        action = choose(view, native)
        if action not in view.legal_actions:
            raise PerceptionError("V13.1 selection outside the verified menu")
        if self.replay_audit is not None:
            self.replay_audit("v13_1_move", {
                "version": view.context.version, "phase": view.context.kind,
                "native": asdict(native), "selected": asdict(action),
            })
        return action

    def _ordinary_action(self, view):
        if self.ordinary is not None and self.ordinary[0] == view:
            return self.ordinary[1]
        prepared = self._prepared_trade(view)
        if prepared is not None and prepared[1] in view.legal_actions:
            if self.replay_audit is not None:
                self.replay_audit("prepared_trade_used", {"version": view.context.version, "decision": "action"})
            return prepared[1]
        menu = self._menu(view)
        selected = self._request(view, menu)
        return view.legal_actions[menu.index(selected)]

    def preview_search(self, view):
        """Queue the panel on the same background worker used by trades."""
        search = self._prepare_background(view, floors=self.hand_memory.floors.copy())
        self.panel_search = self._background_queue().submit(search)
        return self.panel_search.result

    def _prepare_background(self, view, *, floors, history=None):
        seats = self.seats

        def search():
            preview = self._warm_background()
            self.background_sequence += 1
            preview.game_id = f"{self.game_id}-preview-{self.background_sequence}"
            preview.board = None
            preview.seats = seats
            preview.sequence = 0
            preview.ordinary = None
            preview.hand_memory.floors = floors
            try:
                if history is not None and history.remaining:
                    quote = preview._native_quote(view, history, timeout=2)
                    ordinary = preview.ordinary[1] if preview.ordinary is not None else None
                    if quote is not None or ordinary is not None:
                        preview._end_background_game()
                        return quote, ordinary
                menu = preview._menu(view)
                selected = preview._request(view, menu, timeout=5 if history is None else 2)
                action = view.legal_actions[menu.index(selected)]
                preview._end_background_game()
                return preview._refine_action(view, action) if history is None else (None, action)
            except Exception:
                # A failed speculative request may leave an unread reply.
                self._discard_background()
                raise

        return search

    def _end_background_game(self):
        self._send({"type": "after", "game_id": self.game_id, "winner": None, "truncated": True})
        self.worker_ready = False

    def _trade_search_key(self, view, floors):
        card_events = {f"PLAY_{card}" for card in DEVELOPMENT_CARDS[1:-1]}
        return (
            replace(
                view, context=replace(view.context, version=0), beliefs=(), hand_posterior=None,
                events=tuple(event for event in view.events if event.kind in card_events),
            ),
            floors,
        )

    def start_trade_followup(self, view, history, *, offer=None):
        if self.cleanup is None or not view.legal_actions:
            return
        floors = self.hand_memory.floors.copy()
        if offer is None:
            for _, _, future in self.trade_searches:
                future.cancel()
            self.trade_searches.clear()
        else:
            seat = offer.recipient
            floors[seat] = resource_vector(
                max(0, held - sent) + received
                for held, sent, received in zip(floors.get(seat, ZERO), offer.receive, offer.give, strict=True)
            )
        if self.panel_search is not None:
            self.panel_search.cancel()
        key = self._trade_search_key(view, floors)
        search = self._prepare_background(view, history=history, floors=floors)
        self.trade_searches.append((key, history, self._background_queue().submit(search)))

    def _prepared_trade(self, view, history=None):
        if not self.trade_searches:
            return None
        key = self._trade_search_key(view, self.hand_memory.floors)
        for expected, before, future in self.trade_searches:
            if expected != key or not future.done() or future.cancelled() or future.exception() is not None:
                continue
            if history is not None and (history.remaining, history.attempted) != (before.remaining, before.attempted):
                continue
            return future.result()
        return None

    def _funds_rival_win(self, view, seat, give, receive):
        if self.version == "v13":
            return False
        from ...v13_1.trading import gives_rival_win

        veto = gives_rival_win(view, seat, give, receive, floors=self._required_hands(view, {}))
        if veto and self.replay_audit is not None:
            self.replay_audit("v13_1_rival_win", {
                "version": view.context.version, "partner": seat, "give": give, "receive": receive,
            })
        return veto

    def reply_to_offer(self, view, *, allow_counter):
        action = self._native_reply(view, allow_counter=allow_counter)
        if self.version == "v13" or action.kind not in ("ACCEPT_TRADE", "COUNTER_TRADE"):
            return action
        offer = view.context.offer
        give, receive = (action.give, action.receive) if action.kind == "COUNTER_TRADE" else (
            offer.receive, offer.give,
        )
        if self._funds_rival_win(view, offer.proposer, give, receive):
            return next((a for a in view.legal_actions if a.kind == "REJECT_TRADE"), action)
        return action

    def _native_reply(self, view, *, allow_counter):
        if len(view.legal_actions) == 1 and not allow_counter:
            return view.legal_actions[0]
        offer = view.context.offer
        pending = _offer(offer.proposer, [self.seat], offer.give, offer.receive)
        menu = self._menu(view)
        try:
            selected = self._request(
                view, menu, offer=pending, required={offer.proposer: offer.give},
                trades={"counter": {}} if allow_counter else None,
            )
        except OpenSeatInventoryError as error:
            # A verified decline needs no hidden-card hypothesis.
            reject = next((action for action in view.legal_actions if action.kind == "REJECT_TRADE"), None)
            if reject is None:
                raise
            if self.replay_audit is not None:
                self.replay_audit("incoming_trade_inventory_conflict", {
                    "version": view.context.version, "offer_id": offer.offer_id, "reason": str(error),
                })
            return reject
        if selected in menu:
            return view.legal_actions[menu.index(selected)]
        terms = selected[1]
        give, receive = (
            resource_vector(terms[key].get(card, 0) for card in RESOURCE_NAMES)
            for key in ("get", "give")
        )
        if (give, receive) == (offer.receive, offer.give):
            return next(action for action in view.legal_actions if action.kind == "ACCEPT_TRADE")
        return Action("COUNTER_TRADE", partner=offer.proposer, give=give,
                      receive=receive, offer_id=offer.offer_id)

    def discard(self, view):
        choices = discard_menu(view.hand, view.context.discard_remaining)
        return self.act(replace(view, legal_actions=choices))

    def propose_quote(self, view, history, *, timeout=None):
        if self._winning_route(view):
            return None
        if self.version == "v13":
            return self._native_quote(view, history, timeout=timeout)
        from ...v13_1.play import urgent_road, urgent_settlement
        from ...v13_1.trading import select_quote

        claim = urgent_settlement(view) or urgent_road(view)
        if claim is not None:
            self.ordinary = view, claim
            if self.replay_audit is not None:
                self.replay_audit("v13_1_race", {"version": view.context.version, "action": asdict(claim)})
            return None
        proposal = self._native_quote(view, history, timeout=timeout)
        return select_quote(
            view, history, proposal, audit=self.replay_audit, floors=self._required_hands(view, {}),
        )

    def _native_quote(self, view, history, *, timeout=None):
        prepared = self._prepared_trade(view, history)
        if prepared is not None:
            quote, action = prepared
            if self.replay_audit is not None:
                self.replay_audit("prepared_trade_used", {"version": view.context.version, "decision": "offer"})
            if action is not None:
                self.ordinary = view, action
            return quote
        menu = self._menu(view)
        seats = view.context.eligible_partners
        offer_menu = {"to": seats, "left": history.remaining}
        if self.exact_offers:
            excluded = _repeat_ask_exclusions(view, history) if self.version == "v13.1" else ()
            if excluded and self.replay_audit is not None:
                self.replay_audit("offer_search_exclusions", {
                    "version": view.context.version, "reason": "repeat_one_for_two",
                    "prices": len(excluded), "attempted": sorted(history.attempted),
                })
            # The worker's attempted field is its price exclusion list. Keep
            # the additional search constraints out of the real turn ledger.
            offer_menu.update(
                exact_two_card_terms=True, compare_builds=True,
                attempted=[
                    {"to": [partner], "give": cards(payment), "get": cards(receipt)}
                    for partner, payment, receipt in sorted(history.attempted)
                    if partner in seats and (payment, receipt) not in excluded
                ] + [
                    {"to": list(seats), "give": cards(payment), "get": cards(receipt)}
                    for payment, receipt in excluded if seats
                ],
            )
        selected = self._request(view, menu, trades={"offer": offer_menu}, timeout=timeout)
        if selected in menu:
            self.ordinary = view, view.legal_actions[menu.index(selected)]
            return None
        terms = selected[1]
        give, receive = (
            resource_vector(terms[key].get(name, 0) for name in RESOURCE_NAMES)
            for key in ("give", "get")
        )
        if not any(give) or not any(receive):
            return None
        if self.exact_offers:
            audience = tuple(terms["to"])
            if (
                audience and sum(give) <= 2 and sum(receive) <= 2
                and (give, receive) not in excluded
                and all(count <= owned for count, owned in zip(give, view.hand, strict=True))
                and all(seat in seats and (seat, give, receive) not in history.attempted for seat in audience)
            ):
                return QuoteRequest(audience, give, receive)
            return None

        # Keep the native terms when they fit. For smaller bundles, round the
        # proportional payment up and cap it at two cards.
        offered = sorted(
            (index for index, count in enumerate(give) for _ in range(count)),
            key=lambda index: -view.hand[index],
        )
        requested = sorted(
            (index for index, count in enumerate(receive) for _ in range(count)),
            key=lambda index: (view.hand[index], -receive[index]),
        )
        request_options = [requested[:2]]
        if len(requested) > 1:
            request_options.extend([index] for index in dict.fromkeys(requested))
        for request in request_options:
            price = min(2, (len(offered) * len(request) + len(requested) - 1) // len(requested))
            payment = Counter(offered[:price])
            wanted = Counter(request)
            small_give = resource_vector(payment[index] for index in range(len(give)))
            small_receive = resource_vector(wanted[index] for index in range(len(receive)))
            audience = tuple(seat for seat in terms["to"] if seat in seats and
                             (seat, small_give, small_receive) not in history.attempted)
            if audience:
                return QuoteRequest(audience, small_give, small_receive)
        return None

    def choose_partner(self, view, quote, willing):
        deal = self.choose_visible_deal(view, quote, willing, ())
        return deal.recipient if deal else None

    def choose_visible_deal(self, view, quote, willing, counters):
        if self.version == "v13.1":
            willing = tuple(
                seat for seat in willing if not self._funds_rival_win(view, seat, quote.give, quote.receive)
            )
            counters = tuple(
                c for c in counters if not self._funds_rival_win(view, c.proposer, c.receive, c.give)
            )
        pending = _offer(self.seat, quote.audience, quote.give, quote.receive)
        revisions = {offer.proposer: offer for offer in counters}
        options = {seat: quote.for_seat(seat) for seat in willing} | revisions
        if not options:
            return None
        pending["answers"] = {
            str(seat): "counter" if seat in revisions else "accept" if seat in willing else "decline"
            for seat in quote.audience
        }
        if revisions:
            pending["counters"] = {
                str(seat): {"give": cards(offer.receive), "get": cards(offer.give)}
                for seat, offer in revisions.items()
            }
        legal = [["cancel"], *(["confirm", {"partner": seat}] for seat in sorted(options))]
        required = dict.fromkeys(willing, quote.receive) | {seat: offer.give for seat, offer in revisions.items()}
        if self.replay_audit is not None:
            self.replay_audit("buyer_menu", {
                "version": view.context.version, "quote_id": quote.quote_id,
                "willing": tuple(willing), "counters": [asdict(row) for row in counters],
                "review_eligible": bool(revisions),
            })
        try:
            choice = self._request(view, legal, offer=pending, picking=True, required=required)
        except OpenSeatInventoryError as error:
            # A stale hidden-bank estimate can conflict with the sellers'
            # combined promises. Cancel this invitation and keep the turn.
            if self.replay_audit is not None:
                self.replay_audit("buyer_inventory_conflict", {
                    "version": view.context.version, "quote_id": quote.quote_id, "reason": str(error),
                })
            return None
        native = None if choice[0] == "cancel" else options[choice[1]["partner"]]
        if not revisions:
            return native
        review_input = (view, quote, willing, counters, native, self._required_hands(view, required))
        if self.replay_audit is None:
            choice, status = self.review(*review_input)
        else:
            choice, status = self.review(*review_input, audit=self.replay_audit)
            self.replay_audit("buyer_selection", {
                "version": view.context.version, "status": status,
                "native": asdict(native) if native is not None else None,
                "selected": asdict(choice) if choice is not None else None,
            })
        self.buyer_reviews[status] += 1
        return choice

    def finish_game(self, winner):
        if not self.worker_ready:
            # A resumed CLI can attach to a score the site already posted.
            return {"policy": self.version, "native_decisions": 0, "buyer_reviews": {}}
        self._send({
            "type": "after", "game_id": self.game_id, "winner": self.seats[winner], "truncated": False,
        })
        self.worker.close(wait=3)
        self.worker_log.seek(0)
        stats = next((json.loads(line) for line in self.worker_log if line.startswith('{"type":"stats"')), None)
        if (
            stats is None or stats.get("decisions") != self.sequence or stats.get("lost") is not False
            or stats.get("fair") is not True or stats.get("iterations") != _LIVE_VISITS * stats.get("searches", -1)
        ):
            raise PerceptionError("the completed match has no intact Compact256 worker receipt")
        return {"policy": self.version, "native_decisions": self.sequence, "native_searches": stats["searches"],
                "native_visits": _LIVE_VISITS, "native_fallbacks": stats["fallbacks"],
                "buyer_reviews": dict(self.buyer_reviews)}


def _released_review(name, *, cleanup=None):
    contracts = import_module(f"{name}.contracts")
    market = import_module(f"{name}.dynamic_market")
    buyer = import_module(f"{name}.adapters.native_singleton_buyer")
    pricing = import_module(f"{name}.adapters.native_counter_price")
    reader = import_module(f"{name}.adapters.observation_io").view_from_dict
    try:
        buyer_identity = buyer.native_trade_identity(model_name=buyer.VALUE_GPTQ)
    except FileNotFoundError:
        def review_without_scorer(view, quote, willing, counters, native, required, *, audit=None):
            return native, "model_unavailable"

        return review_without_scorer, {"status": "model_unavailable"}
    if buyer_identity["checkpoint_sha256"] != buyer.SERVICE_ID["checkpoint_sha256"]:
        raise ValueError("installed V13 value checkpoint differs from the audited checkpoint")
    manifest = buyer_identity["manifest_sha256"]
    if manifest == _REBUILT_VALUE_SERVICE:
        buyer_identity = {**buyer_identity, "service_build": "browser-rebuild"}
    elif manifest != buyer.SERVICE_ID["manifest_sha256"]:
        raise ValueError("installed V13 value service differs from the approved builds")
    if cleanup is None:
        def get_service():
            return buyer.warm_native_trade(model_name=buyer.VALUE_GPTQ)
    else:
        native_trade = import_module(f"{name}.compact_native_trade")
        executor = cleanup.enter_context(ThreadPoolExecutor(max_workers=1, thread_name_prefix="colonist-scorer"))
        warming = executor.submit(native_trade.prime_native_trade, model_name=buyer.VALUE_GPTQ)

        def get_service():
            if not warming.done():
                return None
            return warming.result()

        def close_service():
            try:
                warming.result().close()
            except (OSError, RuntimeError, ValueError):
                _LOG.debug("V13 scorer warmup failed", exc_info=True)

        cleanup.callback(close_service)

    def ask(request):
        return get_service().ask(request)

    def review(view, quote, willing, counters, native, required, *, audit=None):
        if cleanup is not None:
            try:
                if get_service() is None:
                    return native, "model_unavailable"
            except (OSError, RuntimeError, ValueError):
                return native, "model_unavailable"
        willing = tuple(seat for seat in quote.audience if seat in willing)
        counter_by_seat = {offer.proposer: offer for offer in counters}
        counters = tuple(counter_by_seat[seat] for seat in quote.audience if seat in counter_by_seat)
        rng = Random(view.context.version)
        worlds = tuple(dict.fromkeys(public_hand_sample(view, required, rng) for _ in range(32)))
        weights = (1 / len(worlds),) * len(worlds)
        beliefs = tuple(
            contracts.ResourceBelief(
                seat, tuple(sum(draw) / len(worlds) for draw in cards_by_resource),
                tuple(map(min, cards_by_resource)), tuple(map(max, cards_by_resource)),
                tuple(map(pvariance, cards_by_resource)),
                seat == view.player_id,
            )
            for seat in range(4)
            for cards_by_resource in [tuple(zip(*(world[seat] for world in worlds), strict=True))]
        )
        # The release predates the optional lower bound. Keep the full
        # observation in browser planning and remove only that extension
        # at the older schema boundary, retaining the sampled finite bank.
        visible = replace(
            reader(observation_to_dict(replace(view, bank_lower_bound=None))), beliefs=beliefs,
            hand_posterior=contracts.HandPosterior(tuple(range(4)), worlds, weights),
        )
        # Trade panels hide ordinary controls. The released buyer models the
        # spending menu after the panel closes, using the same before-wallet.
        cards_in_menu = tuple(action for action in visible.legal_actions if action.kind in pricing._UNCHANGED)
        try:
            ordinary = pricing._ordinary_menu(visible, visible.hand, cards_in_menu)
        except pricing.UnsupportedProjection:
            return native, "unsupported_menu"
        visible = replace(visible, legal_actions=ordinary)
        counter_options = tuple(
            contracts.TradeOffer(**{**asdict(row), "offer_id": f"{quote.quote_id}-counter-{row.proposer}"})
            for row in counters
        )
        public_options = dict(zip(counter_options, counters, strict=True))
        proposal = market.Quote(**asdict(quote))
        if native in counters:
            fallback = next(wire for wire, public in public_options.items() if public == native)
        else:
            fallback = None if native is None else contracts.TradeOffer(**asdict(native))
        def score(request):
            if audit is not None:
                audit("scorer_request", {"version": view.context.version, "payload": request})
            response = ask(request)
            if audit is not None:
                audit("scorer_reply", {"version": view.context.version, "payload": response})
            return response

        result = buyer.review_menu(visible, proposal, willing, counter_options, fallback, score)
        if audit is not None:
            audit("buyer_review", {"version": view.context.version, "result": asdict(result)})
        if result.selection is None:
            return None, result.status
        if result.selection in public_options:
            return public_options[result.selection], result.status
        return TradeOffer(**asdict(result.selection)), result.status

    return review, buyer_identity


@contextmanager
def v13_live_policy(version="v13"):
    root = Path(environ.get("COLONIST_V13_EVALUATOR", "")).expanduser() / "src" / "colonist_rl"
    if not (root / "__init__.py").is_file():
        raise PerceptionError("set COLONIST_V13_EVALUATOR to the restored V13.0.0 evaluator")
    name = "_colonist_v13_release"
    spec = util.spec_from_file_location(name, root / "__init__.py")
    package_module = util.module_from_spec(spec)
    sys.modules[name] = package_module
    try:
        spec.loader.exec_module(package_module)
        compact = import_module(f"{name}.adapters.compact256")
        package, bridge = compact._configuration()
        compact_identity = {
            **compact.compact_identity(package, bridge),
            "visits": _LIVE_VISITS,
            "inference_threads": _LIVE_INFERENCE_THREADS,
        }
        package, offer_identity = live_offer_worker(package)
        if offer_identity is not None:
            compact_identity = {**compact_identity, **offer_identity}
        with ExitStack() as cleanup:
            review, buyer_identity = _released_review(name, cleanup=cleanup)

            def open_win_scorer():
                # Use a separate session so odds requests never take the live
                # buyer's service lock or participate in move selection.
                native = import_module(f"{name}.compact_native_trade")
                binary, graph = native._deployment(native.VALUE_GPTQ)
                return native._PriorProcess(binary, graph, value_digest=native.VALUE_ONLY[native.VALUE_GPTQ])

            def create(seat):
                policy = LiveV13(
                    seat, compact, review, package, bridge, cleanup,
                    exact_offers=offer_identity is not None, version=version,
                )
                policy.replay_identity = {"native": compact_identity, "scorer": buyer_identity, "strategy": version}
                if buyer_identity.get("status") != "model_unavailable":
                    policy.open_win_scorer = open_win_scorer
                return policy
            yield create
    finally:
        for module in tuple(sys.modules):
            if module == name or module.startswith(f"{name}."):
                del sys.modules[module]
