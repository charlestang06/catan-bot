"""Infer VP cards in a rival's hand from information visible at the decision."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from math import comb, exp

from ..contracts import DEVELOPMENT_CARDS, ZERO, Observation, PublicPlayer, VisibleEvent

_BUYS = "BUY_DEVELOPMENT_CARD"
_PLAYS = {
    "PLAY_KNIGHT",
    "PLAY_KNIGHT_CARD",
    "PLAY_YEAR_OF_PLENTY",
    "PLAY_MONOPOLY",
    "PLAY_ROAD_BUILDING",
}
_BUILDS = {"BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY"}
_TURN_SIGNALS = {_BUYS, *_PLAYS, *_BUILDS, "DICE_ROLL", "ROLL"}
# Skip-only fit on the five STAC development games. See the hidden_vp experiment.
_PASSED_TURN_LOG_ODDS = 0.64390576346


def unseen_development(view: Observation, *, public_only: bool = False) -> tuple[int, int, int]:
    """Unknown VP, Knight and other action cards, including cards held by rivals."""
    played = Counter(kind for _, kind in {(e.sequence, e.kind) for e in view.events})
    played["PLAY_KNIGHT"] = sum(p.played_knights for p in view.players)
    remaining = [
        max(0, total - held - played["PLAY_" + kind])
        for total, held, kind in zip(
            view.rules.development_cards,
            ZERO if public_only else view.development,
            DEVELOPMENT_CARDS,
            strict=True,
        )
    ]
    return remaining[-1], remaining[0], sum(remaining[1:-1])


@dataclass
class _Turn:
    started: bool = False
    buys: int = 0
    played: bool = False
    spending: int = 0


def _observable_holding(events: Sequence[VisibleEvent], seat: int, held: int):
    """Trace the guaranteed surviving fraction over the last two complete owner turns.

    A turn at the left edge may be missing a pre-roll play or a purchase. Only use
    turns whose preceding boundary is visible. Each later buy may account for one
    of today's cards, so it reduces the fraction we can trace to an earlier turn.
    """
    if not held:
        return 0.0, 0.0, 0.0
    finished = []
    turn = _Turn()
    have_start = False
    seen = set()
    for event in events:
        key = event.sequence, event.kind, event.actor
        if key in seen:
            continue
        seen.add(key)
        if event.kind == "END_TURN":
            if have_start and event.actor == seat:
                finished.append(turn)
            have_start = True
            turn = _Turn()
        elif have_start and event.actor == seat and event.kind in _TURN_SIGNALS:
            turn.started = True
            if event.kind == _BUYS:
                turn.buys += 1
            elif event.kind in _PLAYS:
                turn.played = True
            elif event.kind in _BUILDS:
                turn.spending += sum(event.give)

    surviving = held
    retained = skipped = spending = 0.0
    if turn.started:
        surviving = max(0, surviving - turn.buys)
        retained = surviving / held
    for index, completed in enumerate(reversed(finished[-2:])):
        surviving = max(0, surviving - completed.buys)
        share = surviving / held
        if index == 0 and not turn.started:
            retained = share
        if not completed.played:
            skipped += share
            spending += share * completed.spending / 4.0
    return retained, skipped, spending


def retained_fraction(events: Sequence[VisibleEvent], seat: int, held: int) -> float:
    """Fraction demonstrably held since the start of the latest observable own turn."""
    return _observable_holding(events, seat, held)[0]


def holding_features(events: Sequence[VisibleEvent], seat: int, held: int) -> tuple[float, float]:
    """Completed turns passed and resources spent on builds in those turns (in fours)."""
    _, skipped, spending = _observable_holding(events, seat, held)
    return skipped, spending


def holding_log_weight(events: Sequence[VisibleEvent], seat: int, held: int) -> float:
    """Log odds adjustment for cards that have survived observed chances to play."""
    skips, _ = holding_features(events, seat, held)
    return _PASSED_TURN_LOG_ODDS * skips


def vp_count_distribution(
    victory: int, non_victory: int, held: int, log_weight: float = 0.0
) -> tuple[float, ...]:
    """Probability of k VPs in held cards, with a log-odds adjustment per VP."""
    if min(victory, non_victory, held) < 0 or held > victory + non_victory:
        raise ValueError("held cards must fit in the unseen deck and rival hands")
    # Subtract the largest feasible exponent so even extreme odds stay finite.
    low, high = max(0, held - non_victory), min(held, victory)
    anchor = high if log_weight >= 0 else low
    weights = [0.0] * (high + 1)
    for k in range(low, high + 1):
        weights[k] = comb(victory, k) * comb(non_victory, held - k) * exp(log_weight * (k - anchor))
    total = sum(weights)
    return tuple(w / total for w in weights)


@dataclass(frozen=True)
class HiddenVPEstimate:
    held: int
    count_probabilities: tuple[float, ...]

    @property
    def probability_any(self) -> float:
        return 1.0 - self.count_probabilities[0]

    @property
    def expected_vp(self) -> float:
        return sum(k * p for k, p in enumerate(self.count_probabilities))

    @property
    def probability_per_card(self) -> float | None:
        """Chance that a uniformly selected card from this hand is a VP."""
        return self.expected_vp / self.held if self.held else None


def estimate_hidden_vp(
    view: Observation, rival: PublicPlayer, *, public_only: bool = False
) -> HiddenVPEstimate:
    """Use a player's legitimate information, or only spectator information for a public trace."""
    if rival.player_id == view.player_id and not public_only:
        raise ValueError("the observer already knows their own hidden VP count")
    victory, knights, other = unseen_development(view, public_only=public_only)
    weight = holding_log_weight(view.events, rival.player_id, rival.development_count)
    probabilities = vp_count_distribution(victory, knights + other, rival.development_count, weight)
    return HiddenVPEstimate(rival.development_count, probabilities)
