"""Use the shared policy market hooks for visible Colonist player offers."""

from __future__ import annotations

from dataclasses import replace
from time import monotonic

from ...contracts import RESOURCES, Action, DecisionContext, resource_vector
from ...dynamic_market import Quote, QuoteRequest, TurnLedger
from ...trades import validate_trade_offer
from ..errors import PerceptionError
from .canvas_counter import (
    TAKE_COUNTER,
    choose_counter,
    choose_wildcard_counter,
    counter_receipts,
    directed_counter_rows,
    verify_counter_choice,
)
from .canvas_turn import main_purchase_menu, robber_policy_view, tool_point
from .seat import _valid_quote

_MIN_SECONDS_TO_POST_QUOTE = 15
_QUOTE_REPLY_SECONDS = 8
_WILLING_REVIEW_SECONDS = 1.0


class CanvasMarket:
    def __init__(self, policy):
        self.policy = policy
        self.history = TurnLedger()
        self.skip_offer_turn = None
        self.proposal = None
        self.outstanding = None
        self._proposal_key = None
        self.resolve_after = None
        self._willing_since = {}
        self._pending_buyer = False
        self._partner_key = None
        self._partner_action = None
        self._quote_feed = None
        self._trade_before = None
        self._prepared_payment = False
        self._counter_choices = {}
        self.counter_selection = None
        self.replied = set()
        self._reply_view = None
        self._reply_action = None
        self._visible_turn = None
        self._wildcard_key = None
        self._discard_key = None
        self._discard_action = None

    def discard(self, view):
        roll = next((e for e in reversed(view.events) if e.kind == "DICE_ROLL"), None)
        if roll is not None and (roll.actor is None or roll.count != 7):
            roll = None
        if (
            view.context.kind != "DISCARD"
            or sum(view.hand) <= view.rules.robber_discard_threshold
            or view.context.discard_remaining != sum(view.hand) // 2
        ):
            raise PerceptionError("the visible discard requirement does not match the player's hand")
        # Opponents can finish their discards while the guest's selection is being
        # verified. That changes their holdings, but the guest keeps one decision.
        key = (view.context.turn_number, view.hand, view.context.discard_remaining)
        if key == self._discard_key:
            return self._discard_action
        turn_owner = roll.actor if roll is not None else view.context.turn_owner
        discard = getattr(self.policy, "discard", None)
        if callable(discard):
            decision = replace(view, context=replace(view.context, turn_owner=turn_owner))
            action = discard(decision)
            if (
                action.kind != "DISCARD_BATCH"
                or sum(action.give) != view.context.discard_remaining
                or any(count > held for count, held in zip(action.give, view.hand, strict=True))
            ):
                raise PerceptionError("policy selected a discard outside the remaining hand")
            self._discard_key, self._discard_action = key, action
            return action
        draft = list(view.hand)
        for left in range(view.context.discard_remaining, 0, -1):
            menu = tuple(
                Action("DISCARD_RESOURCE", resource=resource)
                for resource, n in zip(RESOURCES, draft, strict=True)
                if n
            )
            decision = replace(
                view,
                hand=tuple(draft),
                legal_actions=menu,
                players=tuple(
                    replace(player, resource_count=sum(draft))
                    if player.player_id == view.player_id
                    else player
                    for player in view.players
                ),
                bank=(
                    tuple(
                        stock + before - current
                        for stock, before, current in zip(
                            view.bank,
                            view.hand,
                            draft,
                            strict=True,
                        )
                    )
                    if view.bank is not None
                    else None
                ),
                context=replace(view.context, turn_owner=turn_owner, discard_remaining=left),
            )
            action = self.policy.act(decision)
            if action not in menu:
                raise PerceptionError("policy selected a discard outside the remaining hand")
            draft[RESOURCES.index(action.resource)] -= 1
        give = tuple(n - left for n, left in zip(view.hand, draft, strict=True))
        self._discard_key = key
        self._discard_action = Action("DISCARD_BATCH", give=give)
        return self._discard_action

    def observe_turn_owner(self, view, prompt):
        if view.context.kind == "PLAY_TURN" and (
            prompt in ("Roll Dice", "Your Turn")
            or prompt.endswith((" is rolling dice", "'s Turn"))
        ):
            self._visible_turn = (view.context.turn_owner, view.context.version)

    def incoming(self, view, ledger, ids):
        guest_color = next(p.color for p in ledger.players if p.guest)
        if self.outstanding is not None or ledger.prompt != "Answer Trade":
            return None
        incoming = [
            row
            for row in ledger.offers
            if row.recipient == guest_color
            and row.row_id
            and row.replies
            and row.row_id not in self.replied
            and not any(color == guest_color for color, _ in row.responses)
        ]
        if not incoming:
            return None
        exact = [row for row in incoming if row.exact]
        incoming = exact or incoming
        # Trade banners can show the respondent. Use the latest verified
        # turn prompt or roll receipt to identify the player making an offer.
        owner, observed_at = self._visible_turn or (None, -1)
        roll = next((e for e in reversed(view.events) if e.kind == "DICE_ROLL"), None)
        if roll is not None and roll.actor is not None and roll.sequence > observed_at:
            owner = roll.actor
        row = next((r for r in incoming if ids[r.proposer] == owner), None)
        unverified_turn = row is None
        if row is None:
            if len(incoming) != 1:
                return None
            row = incoming[0]
        proposer = ids[row.proposer]
        offer = row.concrete_offer(ids)
        context = DecisionContext(
            "TRADE_RESPONSE",
            view.player_id,
            proposer,
            view.context.version,
            view.context.turn_number,
            has_rolled=True,
            offer=offer,
        )
        directed = replace(view, context=context, legal_actions=())
        actions = {}
        reply_assets = {"icon_check": "ACCEPT_TRADE", "icon_x": "REJECT_TRADE"}
        for asset, point in row.replies:
            kind = reply_assets.get(asset)
            if kind is not None and (
                kind != "ACCEPT_TRADE"
                or row.exact and validate_trade_offer(
                    offer,
                    directed,
                    context,
                )
            ):
                actions[Action(kind, offer_id=row.row_id)] = point
        if not actions:
            return None
        if unverified_turn or not row.exact:
            reject = Action("REJECT_TRADE", offer_id=row.row_id)
            if reject not in actions:
                return None
            fallback = replace(directed, legal_actions=(reject,))
            if unverified_turn or row.counter is None or ledger.composer is not None:
                self._wildcard_key = None
                self._reply_view, self._reply_action = fallback, reject
                return fallback, ((reject, actions[reject]),)
            key = (fallback, row.give, row.receive, row.give_any, row.receive_any)
            if key != self._wildcard_key:
                counter = choose_wildcard_counter(self.policy, directed, row, ids)
                self._reply_action = counter or reject
                self._reply_view = replace(directed, legal_actions=(self._reply_action,))
                self._wildcard_key = key
            action = self._reply_action
            return self._reply_view, ((action, actions[reject] if action == reject else row.counter),)
        self._wildcard_key = None
        directed = replace(directed, legal_actions=tuple(actions))
        if directed != self._reply_view:
            allow_counter = row.counter is not None and ledger.composer is None
            reply = getattr(self.policy, "reply_to_offer", None)
            if callable(reply):
                selected = reply(directed, allow_counter=allow_counter)
                if selected not in actions and (
                    not allow_counter or not verify_counter_choice(directed, selected)
                ):
                    raise PerceptionError("policy returned an unavailable incoming trade reply")
            else:
                selected = self.policy.act(directed)
                if selected not in actions:
                    raise PerceptionError("policy returned an unavailable incoming trade reply")
                if selected.kind == "REJECT_TRADE" and allow_counter:
                    counter = choose_counter(self.policy, directed)
                    if counter is not None:
                        selected = counter
            self._reply_view, self._reply_action = directed, selected
        selected = self._reply_action
        if selected not in actions:
            if row.counter is None or ledger.composer is not None:
                return None
            directed = replace(directed, legal_actions=(selected,))
            return directed, ((selected, row.counter),)
        return directed, ((selected, actions[selected]),)

    def offer_action(self, view, ledger):
        if view.context.actor != view.player_id:
            return None
        if self.outstanding is not None:
            return None
        propose = getattr(self.policy, "propose_quote", None)
        if (
            not callable(propose)
            or view.context.kind != "PLAY_TURN"
            or not view.context.has_rolled
            or view.context.free_roads
            or view.context.offer
            or self.skip_offer_turn == view.context.turn_number
            or not any(view.hand)
            or Action("END_TURN") not in view.legal_actions
            or ledger.prompt != "Your Turn"
            or (ledger.turn_seconds is not None and ledger.turn_seconds <= _MIN_SECONDS_TO_POST_QUOTE)
            or ledger.composer
            or ledger.offers
            or tool_point(ledger, "icon_trade") is None
        ):
            return None
        if view != self._proposal_key:
            self._proposal_key = view
            self.proposal = None
            history = self.history.history_for(view)
            if not history.remaining:
                return None
            terms = propose(view, history)
            if terms is None:
                return None
            if not isinstance(terms, QuoteRequest):
                raise PerceptionError("policy returned an invalid live quote")
            quote = Quote(
                "draft",
                view.context.version,
                view.context.turn_number,
                view.player_id,
                terms.audience,
                terms.give,
                terms.receive,
            )
            if not _valid_quote(view, quote):
                raise PerceptionError("policy returned an unfunded or ineligible live quote")
            if all(
                (seat, terms.give, terms.receive) in history.attempted for seat in terms.audience
            ):
                return None
            self.proposal = terms
        if self.proposal is None:
            return None
        return Action("OFFER_TRADE", give=self.proposal.give, receive=self.proposal.receive)

    def clear_ended_turn_quote(self, view, ledger, ids):
        if self.outstanding is None or ledger.composer is not None:
            return
        row_id, _, token = self.outstanding
        if view.context.turn_owner == token.proposer and view.context.turn_number <= token.turn:
            return
        if any(row.row_id == row_id and ids.get(row.proposer) == token.proposer for row in ledger.offers):
            return
        self.withdrawn()

    def posted(self, view, action, row, *, feed):
        terms = self.proposal
        if (
            self.outstanding is not None
            or terms is None
            or row.row_id is None
            or not row.exact
            or (action.give, action.receive) != (terms.give, terms.receive)
            or (row.give, row.receive) != (terms.give, terms.receive)
        ):
            raise PerceptionError("live offer was acknowledged without its submitted quote")
        token = self.history.submitted(view, terms)
        self.outstanding = (row.row_id, terms, token)
        self._quote_feed = feed
        self.resolve_after = monotonic() + _QUOTE_REPLY_SECONDS
        self.proposal = None
        prepare = getattr(self.policy, "start_trade_followup", None)
        if callable(prepare):
            self._trade_before = replace(
                view, legal_actions=tuple(a for a in view.legal_actions if a.kind != "OFFER_TRADE"),
            )
            self._prepared_payment = False
            prepare(self._trade_before, self.history.history_for(self._trade_before))
            if len(terms.audience) == 1:
                quote = Quote(row.row_id, view.context.version, view.context.turn_number, view.player_id,
                              terms.audience, terms.give, terms.receive)
                self._prepare_payment(quote, terms.audience[0])

    def _prepare_payment(self, quote, seat):
        before = self._trade_before
        if before is None or self._prepared_payment:
            return
        delta = sum(quote.receive) - sum(quote.give)
        seller = next(p for p in before.players if p.player_id == seat)
        if seller.resource_count < sum(quote.receive):
            return
        hand = resource_vector(
            held - give + receive
            for held, give, receive in zip(before.hand, quote.give, quote.receive, strict=True)
        )
        players = tuple(
            replace(p, resource_count=p.resource_count + delta) if p.player_id == before.player_id
            else replace(p, resource_count=p.resource_count - delta) if p.player_id == seat
            else p
            for p in before.players
        )
        after = replace(before, hand=hand, players=players)
        after = replace(after, legal_actions=(
            *main_purchase_menu(after), *(a for a in before.legal_actions if a.kind.startswith("PLAY_")),
        ))
        self._prepared_payment = True
        self.policy.start_trade_followup(after, self.history.history_for(after), offer=quote.for_seat(seat))

    def refused(self, view, action):
        terms = self.proposal
        if (
            self.outstanding is not None or terms is None
            or (action.give, action.receive) != (terms.give, terms.receive)
        ):
            raise PerceptionError("refused offer does not match the prepared quote")
        token = self.history.submitted(view, terms)
        for seat in terms.audience:
            self.history.decline(token, seat, terms.give, terms.receive)
        self._proposal_key = self.proposal = None

    def finalize(self, view, ledger, ids):
        if self.outstanding is None or view.player_id != view.context.actor:
            return None
        row_id, terms, _ = self.outstanding
        row = next((row for row in ledger.offers if row.row_id == row_id), None)
        if row is None or not row.exact or ids[row.proposer] != view.player_id:
            return None
        if (row.give, row.receive) != (terms.give, terms.receive):
            raise PerceptionError("the posted quote's visible terms changed")
        willing = tuple(ids[color] for color, _ in row.willing if ids[color] in terms.audience)
        key = (view, row.row_id, willing)
        if key != self._partner_key:
            self._partner_action = self._choose_partner(view, row, terms, willing)
            self._partner_key = key
        return self._partner_action

    def _choose_partner(self, view, row, terms, willing):
        if not willing:
            return None
        quote = Quote(
            row.row_id,
            view.context.version,
            view.context.turn_number,
            view.player_id,
            terms.audience,
            terms.give,
            terms.receive,
        )
        if not _valid_quote(view, quote):
            raise PerceptionError("the live quote is no longer funded")
        choose = getattr(self.policy, "choose_partner", None)
        partner = (
            choose(view, quote, willing)
            if callable(choose)
            else next(seat for seat in terms.audience if seat in willing)
        )
        if partner is None:
            return None
        if partner not in willing or type(partner) is not int:
            raise PerceptionError("policy selected a bot without a matching visible acceptance")
        return Action(
            "FINALIZE_TRADE",
            partner=partner,
            give=terms.give,
            receive=terms.receive,
            offer_id=row.row_id,
        )

    def _counter_inputs(self, view, ledger, ids):
        if self.outstanding is None or view.context.actor != view.player_id:
            return None
        parent_id, terms, token = self.outstanding
        if (
            view.context.turn_number != token.turn
            or view.context.turn_owner != view.player_id
            or not view.context.has_rolled
        ):
            return None
        parent = next((row for row in ledger.offers if row.row_id == parent_id), None)
        if parent is None or not parent.exact or ids[parent.proposer] != view.player_id or (
            parent.give, parent.receive
        ) != (terms.give, terms.receive):
            return None
        guest = next(p for p in ledger.players if p.guest)
        names = {p.color: " ".join((p.name or "").split()) for p in ledger.players}
        if len(set(names.values())) != len(names):
            return None
        receipts = counter_receipts(self._quote_feed, ledger.feed)
        candidates = tuple(directed_counter_rows(ledger.offers, guest.color, parent_id))
        for row in candidates:
            if (
                not row.exact
                or row.row_id in (None, parent_id)
                or row.recipient != guest.color
                or ids[row.proposer] not in terms.audience
                or not names[guest.color]
                or not names[row.proposer]
                or (row.receive, row.give) == (terms.give, terms.receive)
                or any(color == guest.color for color, _ in row.responses)
                or sum(other.exact and other.proposer == row.proposer
                       and other.recipient == row.recipient
                       and other.give == row.give and other.receive == row.receive
                       for other in candidates) != 1
                or receipts.count(
                    (names[row.proposer], names[guest.color], row.give, row.receive)
                ) != 1
            ):
                continue
            point = next((point for asset, point in row.replies if asset == "icon_check"), None)
            if point is None:
                continue
            partner = ids[row.proposer]
            offer = row.concrete_offer(ids)
            context = replace(view.context, kind="TRADE_RESPONSE", turn_owner=partner, offer=offer)
            accept = Action("ACCEPT_TRADE", offer_id=row.row_id)
            reject = Action("REJECT_TRADE", offer_id=row.row_id)
            reply = replace(view, context=context, legal_actions=(reject, accept))
            if not validate_trade_offer(offer, reply, context):
                continue
            yield row, point, offer, reply, accept

    def accept_counter(self, view, ledger, ids):
        self.counter_selection = None
        for row, point, offer, reply, accept in self._counter_inputs(view, ledger, ids):
            prior_view, response = self._counter_choices.get(row.row_id, (None, None))
            if reply != prior_view:
                response = self.policy.act(reply)
                if response not in reply.legal_actions:
                    raise PerceptionError("policy returned an unavailable counteroffer reply")
                self._counter_choices[row.row_id] = (reply, response)
            if response == accept:
                action = Action(
                    TAKE_COUNTER, offer_id=row.row_id, partner=offer.proposer,
                    give=row.receive, receive=row.give,
                )
                self.counter_selection = (action, self.outstanding[0])
                return action, point
        return None

    def select_live_deal(self, view, ledger, ids):
        """Offer the policy both exact visible prices and the option to pass."""
        row_id, terms, token = self.outstanding
        parent = next((row for row in ledger.offers if row.row_id == row_id), None)
        if parent is None or not parent.exact or view.context.actor != view.player_id:
            self._willing_since.clear()
            self._pending_buyer = False
            return None
        if (ids[parent.proposer], parent.give, parent.receive) != (view.player_id, terms.give, terms.receive):
            raise PerceptionError("the posted quote's visible terms changed")
        revisions = {offer: point for _, point, offer, _, _ in self._counter_inputs(view, ledger, ids)}
        revised_seats = {offer.proposer for offer in revisions}
        willing = {ids[color]: point for color, point in parent.willing
                   if ids[color] in terms.audience and ids[color] not in revised_seats}
        replied = revised_seats | willing.keys() | {ids[color] for color, _ in parent.responses}
        declined = {ids[color] for color, status in parent.responses if status == "rejected"}
        for seat in declined.intersection(terms.audience):
            self.history.decline(token, seat, terms.give, terms.receive)
        now = monotonic()
        self._willing_since = {seat: self._willing_since.get(seat, now) for seat in willing}
        # The idle callback can cross the deadline just after this frame.
        # Give a live buyer one chance to evaluate the current prices first.
        self._pending_buyer = bool(willing or revisions) and callable(
            getattr(self.policy, "choose_visible_deal", None)
        )
        if set(terms.audience) <= declined and not willing and not revisions:
            self.resolve_after = now
        waiting = not set(terms.audience) <= replied and now < self.resolve_after
        early_review = getattr(self.policy, "version", None) == "v13.1" and any(
            now - since >= _WILLING_REVIEW_SECONDS for since in self._willing_since.values()
        )
        if waiting and not early_review:
            if willing:
                quote = Quote(row_id, view.context.version, view.context.turn_number, view.player_id,
                              terms.audience, terms.give, terms.receive)
                self._prepare_payment(quote, next(iter(willing)))
            return None
        if not willing and not revisions:
            return None
        quote = Quote(row_id, view.context.version, view.context.turn_number, view.player_id,
                      terms.audience, terms.give, terms.receive)
        if not _valid_quote(view, quote):
            raise PerceptionError("the live quote is no longer funded")
        key = (view, quote, tuple(willing), tuple(revisions))
        if key != self._partner_key:
            self._partner_action = self.policy.choose_visible_deal(view, quote, tuple(willing), tuple(revisions))
            self._partner_key = key
        chosen = self._partner_action
        if chosen is None:
            self._pending_buyer = False
            if not waiting:
                self.resolve_after = now
            return None
        if chosen in revisions:
            action = Action(TAKE_COUNTER, offer_id=chosen.offer_id, partner=chosen.proposer,
                            give=chosen.receive, receive=chosen.give)
            self.counter_selection = (action, row_id)
            return action, revisions[chosen]
        if chosen not in tuple(quote.for_seat(seat) for seat in willing):
            raise PerceptionError("policy selected a price outside the visible trade menu")
        action = Action("FINALIZE_TRADE", partner=chosen.recipient, give=chosen.give,
                        receive=chosen.receive, offer_id=row_id)
        return action, willing[chosen.recipient]

    def settled(self, result, *, counter_binding=None):
        if self.outstanding is None:
            raise PerceptionError("no tracked player quote matches the transfer")
        row_id, terms, token = self.outstanding
        action = result.action
        bound = (
            counter_binding == (action, row_id)
            if action.kind == TAKE_COUNTER
            else row_id == action.offer_id and (action.give, action.receive) == (terms.give, terms.receive)
        )
        if not bound or action.partner not in terms.audience:
            raise PerceptionError("the player-trade transfer changed quote or partner")
        quote = Quote(
            action.offer_id,
            result.starting_version,
            result.observation.context.turn_number,
            result.observation.player_id,
            terms.audience,
            action.give,
            action.receive,
        )
        if not self.history.settle(token, quote.for_seat(action.partner)):
            raise PerceptionError("the confirmed player trade has no pending ledger entry")
        self.withdrawn()

    def withdrawable(self):
        return self.outstanding is not None and not self._pending_buyer and monotonic() >= self.resolve_after

    def withdrawn(self):
        self.outstanding = None
        self.resolve_after = None
        self._pending_buyer = False
        self._willing_since.clear()
        self._partner_key = self._partner_action = None
        self.counter_selection = None
        self._quote_feed = None
        self._trade_before = None
        self._prepared_payment = False
        self._counter_choices.clear()

    def act(self, view):
        if view.context.kind == "MOVE_ROBBER":
            return self.policy.act(robber_policy_view(view))
        # Quote/partner hooks already made the market decisions from this exact frame.
        if self._reply_view is not None and replace(
            view, legal_actions=self._reply_view.legal_actions
        ) == self._reply_view:
            return self._reply_action
        special = tuple(
            a
            for a in view.legal_actions
            if a.kind in ("OFFER_TRADE", "FINALIZE_TRADE", TAKE_COUNTER, "DISCARD_BATCH")
        )
        return special[0] if len(special) == 1 else self.policy.act(view)
