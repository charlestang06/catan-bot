"""Deterministic inference using the published turn-credit weights and a public-seat prior."""

from collections import Counter
from hashlib import sha256
from importlib.resources import files
from io import BytesIO
from time import perf_counter_ns

import numpy as np
import torch
from torch import nn

from ..contracts import RESOURCES, Observation
from ..dynamic_market import Quote, QuoteRequest, TurnHistory
from ..neural_policy_id import POLICY_ID
from .audience import MASKS, public_features
from .economic import state
from .graph import BoardGraph
from .heads import MarketHead, MoveHead
from .observations import native_seat_order
from .opening import OpeningResidual, features
from .prices import TERMS, price_menu

_DESCRIPTOR = "202f2c801987bef163c356a71e74479553737f09a79263bd54e1e460e2e943e8"
_WEIGHT_SHA256 = "8db163358147414e0b9e156d8e19a49798ff44e3ab25bf8df8341d4ea3c03e06"
_SETUP = frozenset(("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"))


def _weight_bytes():
    raw = files(__package__).joinpath("weights.pt").read_bytes()
    if sha256(raw).hexdigest() != _WEIGHT_SHA256:
        raise ValueError("The packaged neural policy weights do not match their release checksum")
    return raw


def policy_identity():
    """Authenticate the local tensors without starting the external prior."""
    _weight_bytes()
    return {
        "policy_id": POLICY_ID,
        "research_descriptor_sha256": _DESCRIPTOR,
        "assets": {"weights.pt": _WEIGHT_SHA256},
    }


def _choose(logits):
    # The rated greedy actor takes the first maximum of this exact log-softmax.
    return int(torch.log_softmax(logits / 0.8, dim=-1).argmax())


def _acting_view(view):
    if view.player_id != view.context.actor or not view.legal_actions:
        raise ValueError("This policy requires the acting player's nonempty legal menu")
    return native_seat_order(view)


class NeuralPolicy:
    """A CPU player accepting the native observation, quote ledger and legal menu.

    Create a separate instance for each concurrently active seat. The policy uses
    public state and the acting player's private information. Call close() to
    release its pretrained worker, or use the policy as a context manager.
    """

    identity = "e2e-family-greedy-" + _DESCRIPTOR

    def __init__(self, graph, opening, heads, prior):
        self.graph = graph
        self.opening = opening
        self.heads = heads
        self.prior = prior
        self.begin_game()

    def begin_game(self):
        self.inference_calls = []
        self.forced = Counter()

    def _record(self, kind, view, started):
        self.inference_calls.append(
            {"kind": kind, "phase": view.context.kind, "duration_ns": perf_counter_ns() - started}
        )

    def diagnostics(self):
        durations = [c["duration_ns"] / 1e6 for c in self.inference_calls]
        return {
            "identity": self.identity,
            "calls": list(self.inference_calls),
            "forced": dict(self.forced),
            "p50_ms": float(np.percentile(durations, 50)) if durations else None,
            "p95_ms": float(np.percentile(durations, 95)) if durations else None,
        }

    def _economic_state(self, view, kind, remaining=0):
        graph = self.graph(view)
        public = (graph.seat_state.numpy(), graph.logits.numpy(), graph.win_logits.numpy())
        x, base, mask, _ = state(view, public, kind, remaining)
        z = self.heads["market"].shared(torch.from_numpy(x).unsqueeze(0))
        return z, torch.from_numpy(base), torch.from_numpy(mask)

    def _ordinary_scores(self, view):
        graph = self.graph(view)
        if view.context.kind in _SETUP:
            raw, query, wins = self.prior.forward(view)
            raw = np.asarray(raw, dtype=np.float32)
            context, options = features(view, raw, query, wins)
            prior = self.opening(
                torch.from_numpy(context[None]),
                torch.from_numpy(options[None]),
                torch.from_numpy(raw[None]),
            )[0]
            return self.heads["setup"](graph, prior)
        raw = self.prior.logits(view)
        prior = torch.as_tensor(raw, dtype=torch.float32)
        if prior.shape != (len(view.legal_actions),) or not torch.isfinite(prior).all():
            raise ValueError("The ordinary prior returned invalid scores for this legal menu")
        return self.heads["gameplay"](graph, prior)

    @torch.inference_mode()
    def act(self, view: Observation):
        view = _acting_view(view)
        actions = view.legal_actions
        if len(actions) == 1:
            self.forced[view.context.kind] += 1
            return actions[0]
        started = perf_counter_ns()
        phase = view.context.kind
        if phase == "TRADE_RESPONSE":
            quote = view.context.offer
            if (
                quote is None
                or quote.recipient != view.player_id
                or any(a.offer_id != quote.offer_id for a in actions)
            ):
                raise ValueError(
                    "The pending quote must match the acting recipient and legal replies"
                )
            z, base, _ = self._economic_state(view, "reply")
            accept = base[1] - base[0] + self.heads["market"].reply(z)[0, 0]
            choice = _choose(torch.stack((accept.new_zeros(()), accept)))
            action = next(a for a in actions if (a.kind == "ACCEPT_TRADE") == choice)
        elif phase == "DISCARD":
            z, base, mask = self._economic_state(view, "discard")
            scores = (base + self.heads["market"].discard(z)[0]).masked_fill(~mask, -1e8)
            resource = RESOURCES[_choose(scores)]
            action = next(a for a in actions if a.resource == resource)
        else:
            action = actions[_choose(self._ordinary_scores(view))]
        self._record(
            phase.lower() if phase in ("TRADE_RESPONSE", "DISCARD") else "ordinary", view, started
        )
        return action

    @torch.inference_mode()
    def propose_quote(self, view: Observation, history: TurnHistory) -> QuoteRequest | None:
        view = _acting_view(view)
        if view.player_id != view.context.turn_owner:
            raise ValueError("Only the active turn owner can post a domestic quote")
        started = perf_counter_ns()
        result = None
        if history.remaining > 0:
            menu = price_menu(view, history)
            if len(menu.ids):
                z, _, _ = self._economic_state(view, "quote", history.remaining)
                head = self.heads["market"]
                gate = head.gate(z)[0, 0]
                if _choose(torch.stack((gate.new_zeros(()), gate))):
                    valid = torch.ones((1, len(menu.ids)), dtype=torch.bool)
                    price = _choose(head.terms(z, menu.features[None], valid)[0])
                    case = menu.audience(price)
                    groups, _ = head.partners_and_groups(
                        z, case.features[None], case.eligible[None]
                    )
                    members = MASKS[_choose(groups[0])]
                    audience = tuple(
                        s for s, invite in zip(case.order, members, strict=True) if invite
                    )
                    give, receive = TERMS[menu.ids[price]]
                    result = QuoteRequest(audience, give, receive)
        self._record("joint_offer", view, started)
        return result

    @torch.inference_mode()
    def choose_partner(self, view: Observation, quote: Quote, willing) -> int | None:
        view = _acting_view(view)
        started = perf_counter_ns()
        partner = None
        if willing:
            if quote.proposer != view.player_id or not set(willing) <= set(quote.audience):
                raise ValueError("Partner selection requires this proposer's willing recipients")
            case = public_features(view, quote.give, quote.receive, 0, willing)
            z, _, _ = self._economic_state(view, "partner")
            _, scores = self.heads["market"].partners_and_groups(
                z, case.features[None], case.eligible[None]
            )
            selected = _choose(scores[0])
            if selected < len(case.order):
                partner = case.order[selected]
        self._record("partner", view, started)
        return partner

    def close(self):
        self.prior.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()


def load_policy(*, prior=None) -> NeuralPolicy:
    """Load authenticated first-party tensors and the external ordinary-action prior.

    An injected prior implements logits(view), forward(view) and close(). Forward
    returns legal scores, the 1,216-element query and four relative-seat win probabilities.
    """
    weights = torch.load(BytesIO(_weight_bytes()), map_location="cpu", weights_only=True)
    # Constructing modules initializes parameters before loading. Leave the caller's
    # RNG untouched and load every retained policy tensor strictly.
    with torch.random.fork_rng(devices=[]):
        graph = BoardGraph()
        opening = OpeningResidual(1269, 64)
        heads = nn.ModuleDict(
            {"market": MarketHead(449), "setup": MoveHead(), "gameplay": MoveHead()}
        )
        for module, key in ((graph, "graph"), (opening, "opening"), (heads, "heads")):
            module.load_state_dict(weights[key], strict=True)
            module.eval().requires_grad_(False)
    if prior is None:
        from .prior import load_prior

        prior = load_prior()
    return NeuralPolicy(graph, opening, heads, prior)
