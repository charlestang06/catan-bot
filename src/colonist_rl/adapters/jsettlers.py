"""Stdio worker for the JSettlers2 desktop Practice robot."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import replace

from ..board import BoardSpec, Port, RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import (
    RESOURCES,
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    ResourceBelief,
    Road,
    TradeOffer,
    VisibleEvent,
)
from ..incoming_trade_risk import protect_against_winning_trade
from ..planner.hidden_vp import estimate_hidden_vp
from ..planner.policy import PlannerPolicy
from ..planner.v9_presets import DYNAMIC_V9_BASES, V9_PRESETS, v9_market_type, v9_policy_type
from ..trades import validate_trade_offer

# The five producing terrain types share their numeric resource and port codes.
_RESOURCES = {1: "BRICK", 2: "ORE", 3: "SHEEP", 4: "WHEAT", 5: "WOOD"}
_DYNAMIC_ALIASES = {"v9-dynamic": "v9", "v10-joke": "v9-dynamic-control"}
_DYNAMIC_BASES = {
    **DYNAMIC_V9_BASES,
    **{alias: DYNAMIC_V9_BASES[preset] for alias, preset in _DYNAMIC_ALIASES.items()},
}


class _ClassicBoard:
    def __init__(self, tiles, ports):
        self.tiles = {}
        self.nodes = {}
        self.edges = {}
        coords, terrain, tokens = [], [], []
        for i, (hex_id, resource, token, _, _) in enumerate(tiles):
            # A classic move east adds 0x22, and a move southeast adds 0x20.
            q = ((hex_id & 0xF) - 7) // 2
            r = ((hex_id >> 4) - 7) // 2 - q
            coords.append((q, r))
            terrain.append("DESERT" if resource == 6 else _RESOURCES[resource])
            tokens.append(token)
            self.tiles[hex_id] = i
        board = BoardSpec.from_hexes(coords, terrain, tokens)
        for i, (_, _, _, corners, sides) in enumerate(tiles):
            for native, vertex in zip(corners, board.tile_vertices[i], strict=True):
                if self.nodes.setdefault(native, vertex) != vertex:
                    raise ValueError("JSettlers node geometry disagrees with the classic layout")
            for native, edge in zip(sides, board.tile_edges[i], strict=True):
                if self.edges.setdefault(native, edge) != edge:
                    raise ValueError("JSettlers edge geometry disagrees with the classic layout")
        if (len(self.tiles), len(self.nodes), len(self.edges), len(ports)) != (19, 54, 72, 9):
            raise ValueError("expected a classic 19-hex JSettlers board")
        self.spec = replace(
            board,
            ports=tuple(
                Port(
                    board.edges[self.edges[edge]],
                    _RESOURCES[resource] if resource else None,
                    2 if resource else 3,
                )
                for edge, resource in ports
            ),
        )

    def action(self, record, seats, offer):
        kind, target, partner, resource, second, give, receive = record
        if target is not None:
            mapping = {
                "BUILD_ROAD": self.edges,
                "MOVE_ROBBER": self.tiles,
                "BUILD_CITY": self.nodes,
                "BUILD_SETTLEMENT": self.nodes,
            }
            target = mapping[kind][target]
        return Action(
            kind,
            target=target,
            partner=seats[partner] if partner is not None else None,
            resource=_RESOURCES[resource] if resource is not None else None,
            second_resource=_RESOURCES[second] if second is not None else None,
            give=give if give is not None else ZERO,
            receive=receive if receive is not None else ZERO,
            offer_id=offer.offer_id if offer is not None else None,
        )


def _belief(player, cards, resource_count):
    # JSettlers tracks publicly known cards plus an unknown count. A hidden
    # loss can reset all its known counts. Treat the remaining unknown cards
    # as exchangeable, with bounds independent of the estimated means.
    unknown = resource_count - sum(cards)
    if unknown < 0 or any(card < 0 for card in cards):
        raise ValueError("invalid public resource counts")
    return ResourceBelief(
        player,
        tuple(card + unknown / len(RESOURCES) for card in cards),
        tuple(cards),
        tuple(card + unknown for card in cards),
        (unknown * 0.16,) * len(RESOURCES),
        exact=unknown == 0,
    )


class _Session:
    def __init__(self, opponent=None):
        if opponent is None:
            opponent = os.environ.get("CATAN_PRACTICE_OPPONENT", "v10")
        from ..planner.v9_presets import HAND_FORECAST_PRESETS

        self.forecast = None
        if opponent in HAND_FORECAST_PRESETS:
            from .jsettlers_forecast import NativeHandForecast

            self.forecast = NativeHandForecast()
        opponent = _DYNAMIC_BASES.get(opponent, opponent)
        if opponent == "human-trained":
            from ..planner.human_opponent import HumanTournamentPolicy

            self.policy = HumanTournamentPolicy()
        elif opponent == "v8":
            self.policy = PlannerPolicy()
        elif opponent in V9_PRESETS or opponent in _DYNAMIC_BASES.values():
            self.policy = v9_policy_type(opponent)()
        else:
            raise ValueError(f"Unknown Practice opponent {opponent!r}")
        self.board = None
        self.trace = os.environ.get("CATAN_TRACE", "").lower() == "true"
        self.last_traced_turn = None

    def _trace_hidden_vp(self, view, native):
        if (
            not self.trace
            or view.context.kind != "PLAY_TURN"
            or view.context.actor != view.context.turn_owner
            or view.context.turn_number == self.last_traced_turn
        ):
            return
        self.last_traced_turn = view.context.turn_number
        for player in view.players:
            if player.development_count:
                try:
                    estimate = estimate_hidden_vp(view, player, public_only=True)
                except ValueError:
                    # An inconsistent public inventory has no finite-deck estimate.
                    continue
                print(
                    f"Catan public VP estimate turn={view.context.turn_number} "
                    f"seat={native[player.player_id]} held={estimate.held} "
                    f"VP_per_card={estimate.probability_per_card:.1%} "
                    f"at_least_one_VP={estimate.probability_any:.1%}",
                    file=sys.stderr,
                )

    def choose(self, request):
        (
            board,
            seat,
            first,
            victory,
            phase,
            version,
            turn_number,
            turn,
            rolled,
            played,
            discard,
            free,
            trade,
            players,
            hand,
            dev,
            buildings,
            roads,
            robber,
            menu,
            propose,
            events,
            *trade_replies,
        ) = request
        if board is not None:
            self.board = _ClassicBoard(*board)
            self.last_traced_turn = None
            print(
                f"Catan Practice seat={seat} policy={type(self.policy).__name__} "
                f"model={self.policy.identity}",
                file=sys.stderr,
            )
        if self.board is None:
            raise ValueError("JSettlers did not send the board")

        # The opening policy expects seat 0 to take the first placement.
        native = sorted((player[0] for player in players), key=lambda pn: (pn - first) % 4)
        seats = {pn: index for index, pn in enumerate(native)}
        actor, owner = seats[seat], seats[turn]
        observe_reply = getattr(self.policy, "observe_trade_reply", None)
        if trade_replies and trade_replies[0] is not None and observe_reply is not None:
            quote_version, quote_turn, recipient, accepted = trade_replies[0]
            if recipient in seats and type(accepted) is bool:
                learned = observe_reply(
                    quote_version, quote_turn, seats[recipient], accepted=accepted
                )
                if self.trace and learned:
                    kind = "accept" if accepted else "reject"
                    print(
                        f"Catan Practice trade reply turn={quote_turn} quote={quote_version} "
                        f"proposer={seat} recipient={recipient} outcome={kind}",
                        file=sys.stderr,
                    )
        offer = None
        if trade is not None:
            proposer, give, receive = trade
            offer = TradeOffer(f"jsettlers-{version}", seats[proposer], actor, give, receive)
        actions = tuple(self.board.action(record, seats, offer) for record in menu)
        view = Observation(
            actor,
            self.board.spec,
            replace(RulesConfig.standard(len(seats)), victory_points=victory),
            DecisionContext(
                phase,
                actor,
                owner,
                version,
                turn_number,
                rolled,
                played,
                offer,
                tuple(p for p in range(len(seats)) if p != actor),
                discard,
                free,
            ),
            tuple(
                PublicPlayer(seats[pn], *public)
                for pn, *public, _ in sorted(players, key=lambda p: seats[p[0]])
            ),
            tuple(hand),
            tuple(dev),
            tuple(
                Building(self.board.nodes[node], seats[pn], level) for node, pn, level in buildings
            ),
            tuple(Road(self.board.edges[edge], seats[pn]) for edge, pn in roads),
            self.board.tiles[robber],
            actions,
            tuple(_belief(seats[pn], cards, count) for pn, _, count, *_, cards in players),
            tuple(
                VisibleEvent(
                    n,
                    kind,
                    seats[pn],
                    recipient=seats[pn] if kind in PUBLIC_BUILD_COSTS else None,
                    give=PUBLIC_BUILD_COSTS.get(kind, ZERO),
                )
                for n, kind, pn in events
                if pn in seats
            ),
        )
        if len(trade_replies) > 1:
            remaining = trade_replies[1]
            if type(remaining) is not int or remaining < 0:
                raise ValueError("invalid public development deck count")
            view = replace(view, development_cards_remaining=remaining)
        if len(trade_replies) > 3:
            bank = trade_replies[3]
            if (not isinstance(bank, (list, tuple)) or len(bank) != len(RESOURCES)
                    or any(type(n) is not int or not 0 <= n <= 19 for n in bank)):
                raise ValueError("invalid public tabletop bank snapshot")
            view = replace(view, bank=tuple(bank))
        if self.forecast is not None:
            if board is not None:
                self.forecast = type(self.forecast)()
            packet = trade_replies[2] if len(trade_replies) > 2 else None
            view = self.forecast.attach(view, seats, packet)
        self._trace_hidden_vp(view, native)
        outgoing = self.policy.propose(view) if propose else None
        if outgoing is not None and validate_trade_offer(outgoing, view, view.context):
            return (-1, native[outgoing.recipient], *outgoing.give, *outgoing.receive)
        action = protect_against_winning_trade(view, self.policy.act(view))
        return (actions.index(action),)


def main():
    opponent = os.environ.get("CATAN_PRACTICE_OPPONENT", "v10")
    session = _Session(opponent)
    if opponent in _DYNAMIC_BASES:
        from .jsettlers_market import DesktopMarketPolicy

        preset = _DYNAMIC_ALIASES.get(opponent, opponent)
        session = DesktopMarketPolicy(session, v9_market_type(preset))
        if opponent == "v10-joke":
            session.identity += "+v10-joke"
    for line in sys.stdin:
        print(*session.choose(json.loads(line)), flush=True)


if __name__ == "__main__":
    main()
