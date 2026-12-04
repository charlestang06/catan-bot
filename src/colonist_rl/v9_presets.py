"""Select a V9 outbound pricing policy for a game or a recorded comparison."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .dynamic_trade_policy import DynamicTradePolicy

V9_PLAYERS = ("v9", "v9-direct-price", "v9-negotiated")
DEFAULT_V9_PLAYER = "v9-direct-price"


def _pricing_policy(name: str) -> type[DynamicTradePolicy]:
    if name == "v9":
        name = DEFAULT_V9_PLAYER
    if name == "v9-direct-price":
        from .dynamic_trade_policy import DynamicTradePolicy

        return DynamicTradePolicy
    if name == "v9-negotiated":
        from .negotiated_pricing import NegotiatedPricePolicy

        return NegotiatedPricePolicy
    raise ValueError(f"unknown V9 player {name!r}")


def v9_identity(name: str) -> str:
    return f"public-planner-v9+{_pricing_policy(name).trade_identity}"


def dynamic_v9_player(name: str = "v9") -> DynamicTradePolicy:
    from .planner.v9 import V9Policy

    return _pricing_policy(name)(V9Policy())
