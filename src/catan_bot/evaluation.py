"""Reproducible evaluation with complete four-seat board blocks."""

from __future__ import annotations

import math
import random
import time
from collections import Counter
from collections.abc import Callable
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import asdict, dataclass

import numpy as np
import torch

from .adapters.compact256_warm import warm_compact256
from .adapters.lanzenbrecher import LANZENBRECHER
from .contracts import Action, Observation
from .greedy_no_trade import GreedyNoTrade
from .native_opponents import NATIVE_IDS, NativeOpponentRunner
from .neural_policy_id import POLICY_ID
from .opponents import HeuristicPolicy, RandomPolicy
from .planner.contested_sites import contests
from .planner.trade_timing import TRADE_TIMINGS
from .planner.v9_presets import (
    DYNAMIC_V9_BASES,
    HAND_FORECAST_PRESETS,
    HUMAN_PROXY,
    V9_PLAYERS,
    V9_PRESETS,
    v9_policy_type,
)
from .simulator import FourPlayerGame, corrected_game, require_corrected_game
from .training import _lineup, _MatchDriver, _wilson
from .v13_1 import PANEL_POLICIES


@dataclass(frozen=True)
class CandidatePublicStep:
    """Immediate public transition, observed throughout by the candidate seat."""

    before: Observation
    action: Action
    after: Observation
    terminated: bool
    truncated: bool


def _seed_list(seeds):
    if not isinstance(seeds, (list, tuple)) or not seeds:
        raise ValueError("seeds must be a nonempty explicit list of unique integers")
    if any(type(seed) is not int for seed in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError("seeds must be unique integers (booleans are not seeds)")
    return list(seeds)


def validate_seed_splits(training, validation, final_test) -> None:
    """Reject empty, duplicate, non-integer, or overlapping seed partitions."""
    splits = [set(_seed_list(seeds)) for seeds in (training, validation, final_test)]
    if any(splits[i] & splits[j] for i, j in ((0, 1), (0, 2), (1, 2))):
        raise ValueError("training, validation, and final-test seeds must be disjoint")


def evaluate_blocks(
    policy=None,
    *,
    board_seeds,
    candidate="heuristic",
    baseline="heuristic",
    max_game_steps=20000,
    deterministic=True,
    deadline=None,
    on_game_end=None,
    on_candidate_step: Callable[[CandidatePublicStep], None] | None = None,
    opponent_lineup=None,
    historical_policies=(),
    no_offers=False,
    corrected_topology=False,
    planner_trades: bool | None = None,
    rival_purchases: bool = False,
    bank_settlement: str = "off",
    planner_trade_timing: str = "single",
    planner_pricing: str | None = None,
    waiting_cost: bool = False,
    fourth_seat_road_grant: bool | None = None,
    public_counter_market=False,
) -> dict:
    """Evaluate all four seats per board; ``deadline`` is absolute monotonic time.

    Only complete blocks enter ``outcomes`` and summary metrics. Finished games
    from an interrupted block are retained separately in ``partial_outcomes``.
    A step-limited game is a completed protocol game with ``truncated=True``
    and unresolved ``won=None``. Strict win metrics require all games resolved.
    ``on_game_end`` optionally receives a deep copy of each completed game row,
    before the next game starts. It includes step-truncated games, excludes
    interrupted games, and does not change block aggregation. Callback errors
    propagate after external RNG state and every policy module mode are restored.
    ``on_candidate_step`` receives the candidate's public before/action/after
    transition immediately after each executed candidate action, including its
    terminal action, before any opponent acts. The after view explicitly observes
    the candidate seat even when the next actor changes. With no callback, no
    extra observations are taken. Game diagnostics remain in ``on_game_end``.
    ``no_offers=True`` explicitly suppresses all domestic proposals, including
    lineups without native opponents; the default preserves existing routing.
    ``corrected_topology=True`` selects the opt-in road topology repair.
    ``public_counter_market=True`` applies the V12 table rules to a matched control.
    The named ``candidate="planner"`` uses corrected topology and defaults to
    finish-protected priced offers in public games that allow trading. Pass
    ``planner_trades=False`` to disable only its outgoing offers.
    The directed V9 presets share the V9 deck, dice and steal streams. Use
    ``v9-directed`` as the comparison player for the robber and neural-value policies.
    ``v9-discard-heuristic`` plays the preceding V9 default on those same streams.
    ``v9-dynamic-control`` plays classic V9 with the dynamic market.
    ``planner_trade_timing`` controls when the focal planner may reconsider an offer.
    ``planner_pricing`` can select learned road and development pricing or protected pricing.
    When omitted, the playing preset selects its own prices.
    With ``rival_purchases=True``, compare the next rival purchase after roads and trades.
    With ``waiting_cost=True``, planner outcomes include the first eligible
    card-versus-settlement price and the action taken.
    The optional fourth-seat road grant keeps the planner's chosen pair of sites
    and records whether their order was reversed to collect both road materials.
    """
    seeds = _seed_list(board_seeds)
    return _evaluate_matches(
        policy,
        [(seed, seat) for seed in seeds for seat in range(4)],
        board_seeds=seeds,
        candidate=candidate,
        baseline=baseline,
        max_game_steps=max_game_steps,
        deterministic=deterministic,
        deadline=deadline,
        strict_blocks=True,
        on_game_end=on_game_end,
        on_candidate_step=on_candidate_step,
        opponent_lineup=opponent_lineup,
        historical_policies=historical_policies,
        no_offers=no_offers,
        corrected_topology=corrected_topology,
        planner_trades=planner_trades,
        rival_purchases=rival_purchases,
        bank_settlement=bank_settlement,
        planner_trade_timing=planner_trade_timing,
        planner_pricing=planner_pricing,
        waiting_cost=waiting_cost,
        fourth_seat_road_grant=fourth_seat_road_grant,
        public_counter_market=public_counter_market,
    )


def evaluate_native_reference_blocks(
    *,
    reference,
    board_seeds,
    opponent_lineup,
    deadline,
    max_game_steps=20000,
    no_offers=True,
    on_game_end=None,
) -> dict:
    """Evaluate a privileged native focal reference, outside policy/label routes.

    All four seats are evaluated on every explicit board. The native runner is
    owned by this match loop, never supplied as a public candidate policy.
    Only detached final game diagnostics are exposed; no step/teacher callback
    or model/policy argument is accepted. Native continuations retain the exact
    existing algorithms, source checks, chance semantics and phase shims.
    """
    if reference not in NATIVE_IDS:
        raise ValueError("a pinned native focal reference identity is required")
    if no_offers is not True:
        raise ValueError("native focal references require no_offers=True")
    if opponent_lineup is None:
        raise ValueError("native focal references require an explicit opponent_lineup")
    seeds = _seed_list(board_seeds)
    return _evaluate_matches(
        None,
        [(seed, seat) for seed in seeds for seat in range(4)],
        board_seeds=seeds,
        candidate="heuristic",  # Internal public-selector placeholder, not a policy.
        baseline="heuristic",  # Explicit lineup is the background authority.
        max_game_steps=max_game_steps,
        deterministic=True,
        deadline=deadline,
        strict_blocks=True,
        on_game_end=on_game_end,
        opponent_lineup=opponent_lineup,
        no_offers=True,
        _native_focal_identity=reference,
    )


@warm_compact256()
def _evaluate_matches(
    policy,
    schedule,
    *,
    board_seeds,
    candidate,
    baseline,
    max_game_steps,
    deterministic,
    deadline,
    strict_blocks,
    reject_trades=False,
    on_game_end=None,
    on_candidate_step: Callable[[CandidatePublicStep], None] | None = None,
    opponent_lineup=None,
    historical_policies=(),
    no_offers=False,
    corrected_topology=False,
    planner_trades: bool | None = None,
    rival_purchases: bool = False,
    bank_settlement: str = "off",
    planner_trade_timing: str = "single",
    planner_pricing: str | None = None,
    waiting_cost: bool = False,
    fourth_seat_road_grant: bool | None = None,
    public_counter_market=False,
    _native_focal_identity=None,
):
    """The authoritative evaluation match loop, also used by training.evaluate."""
    if isinstance(policy, NativeOpponentRunner):
        raise TypeError("native opponent runner cannot be a candidate policy")
    if type(no_offers) is not bool:
        raise ValueError("no_offers must be a boolean")
    if type(corrected_topology) is not bool:
        raise ValueError("corrected_topology must be a boolean")
    if _native_focal_identity is not None and (
        _native_focal_identity not in NATIVE_IDS
        or policy is not None
        or candidate != "heuristic"
        or not strict_blocks
        or not no_offers
        or on_candidate_step is not None
    ):
        raise ValueError("native focal selection is evaluation-only without a policy/step callback")
    from .adapters.compact256_runtime import COMPACT256_SELECTORS, compact_identity

    browser_candidate = candidate in PANEL_POLICIES
    compact_candidate = candidate in COMPACT256_SELECTORS
    neural_candidate = candidate == POLICY_ID
    candidates = (
        "heuristic", "random", "graph", "greedy_no_trade", "planner", POLICY_ID,
        *COMPACT256_SELECTORS, *V9_PLAYERS, *PANEL_POLICIES,
    )
    if candidate not in candidates or (candidate == "graph" and policy is None):
        raise ValueError(
            "candidate must be heuristic, random, greedy_no_trade, planner, "
            f"{', '.join(V9_PLAYERS)}, {POLICY_ID}, v12, or a supplied graph policy"
        )
    directed_v9 = candidate in V9_PRESETS
    planner_candidate = candidate == "planner" or directed_v9
    if type(rival_purchases) is not bool or (rival_purchases and candidate != "planner"):
        raise ValueError("rival_purchases must be boolean and requires the planner when enabled")
    if type(waiting_cost) is not bool or (waiting_cost and candidate != "planner"):
        raise ValueError("waiting_cost must be a boolean and requires the planner when enabled")
    if fourth_seat_road_grant is not None and (
        type(fourth_seat_road_grant) is not bool
        or directed_v9
        or (fourth_seat_road_grant and candidate != "planner")
    ):
        raise ValueError("fourth_seat_road_grant must be boolean and requires the planner")
    if bank_settlement != "off" and candidate != "planner":
        raise ValueError("bank_settlement requires the planner candidate")
    v9_candidate = candidate in DYNAMIC_V9_BASES
    if policy is not None and (planner_candidate or v9_candidate or neural_candidate or compact_candidate or browser_candidate):
        raise ValueError(f"{candidate} candidate cannot be combined with a policy")
    if (
        candidate == "greedy_no_trade"
        and policy is not None
        and not isinstance(policy, GreedyNoTrade)
    ):
        raise ValueError("greedy_no_trade candidate requires no policy or a GreedyNoTrade actor")
    baselines = (
        *V9_PLAYERS, "heuristic", "random", "mixed", "greedy_no_trade", LANZENBRECHER,
        *NATIVE_IDS, *COMPACT256_SELECTORS,
    )
    if baseline not in baselines:
        raise ValueError("a known opponent baseline is required")
    if type(max_game_steps) is not int or max_game_steps < 1:
        raise ValueError("max_game_steps must be a positive integer")
    if type(deterministic) is not bool:
        raise ValueError("deterministic must be a boolean")
    if deadline is not None and (
        isinstance(deadline, bool)
        or not isinstance(deadline, (int, float))
        or not math.isfinite(deadline)
    ):
        raise ValueError("deadline must be a finite absolute monotonic time")
    if on_game_end is not None and not callable(on_game_end):
        raise ValueError("on_game_end must be callable or None")
    if on_candidate_step is not None and not callable(on_candidate_step):
        raise ValueError("on_candidate_step must be callable or None")
    opponent_lineup = _lineup(opponent_lineup, allow_native=True)
    has_native = _native_focal_identity is not None or any(
        name in NATIVE_IDS for name in (opponent_lineup or (baseline,))
    )
    opponents = opponent_lineup or (baseline,)
    compact_table = compact_candidate or any(name in COMPACT256_SELECTORS for name in opponents)
    if type(public_counter_market) is not bool:
        raise ValueError("public_counter_market must be a boolean")
    counter_market = compact_table or public_counter_market or browser_candidate
    if counter_market and (
        has_native or LANZENBRECHER in opponents or no_offers or reject_trades
        or ((compact_candidate or browser_candidate) and planner_trades is False)
    ):
        raise ValueError("V12 requires its public domestic market and compatible opponents")
    if counter_market and planner_trade_timing != "single":
        raise ValueError("V12 tables use one shared sequential trade market")
    lanzen_table = LANZENBRECHER in opponents or compact_table
    group_market_candidate = v9_candidate or neural_candidate or compact_candidate or browser_candidate
    from .adapters.catanatron_players import CATANATRON_PLAYERS
    from .adapters.catanrl_v2 import CATANRL_V2
    from .adapters.v89w import V89W

    external_policies = (CATANRL_V2, V89W, *CATANATRON_PLAYERS)
    catanrl_table = CATANRL_V2 in opponents
    v9_table = group_market_candidate or directed_v9 or lanzen_table or counter_market or any(
        name in (*V9_PLAYERS, *external_policies) for name in opponents
    )
    game_driver = _MatchDriver
    if v9_table:
        from .dynamic_play import dynamic_v9_identity, dynamic_v9_player
        from .v9_matches import V9MatchDriver

        game_driver = V9MatchDriver
        corrected_topology = True
    can_offer = (planner_candidate or group_market_candidate) and not no_offers and not has_native
    if planner_trades is None:
        planner_trades = can_offer
    elif type(planner_trades) is not bool:
        raise ValueError("planner_trades must be a boolean or None")
    elif planner_trades and not can_offer:
        raise ValueError(
            "planner_trades requires the planner, public opponents, and enabled offers"
        )
    if (v9_candidate or directed_v9 or neural_candidate or compact_candidate or browser_candidate) and (
        planner_pricing is not None or planner_trade_timing != "single"
    ):
        raise ValueError("V8 pricing and trade timing require the planner candidate")
    if planner_trade_timing not in TRADE_TIMINGS:
        raise ValueError(f"unknown planner trade timing {planner_trade_timing!r}")
    if planner_trade_timing != "single" and not planner_trades:
        raise ValueError("a second trade window requires enabled focal planner offers")
    if planner_pricing not in (None, "protected", "learned"):
        raise ValueError(f"unknown planner pricing {planner_pricing!r}")
    if planner_pricing == "learned" and not planner_trades:
        raise ValueError("learned pricing requires enabled focal planner offers")
    if has_native and deadline is None:
        raise ValueError("native evaluation requires an explicit whole-run deadline")
    historical = tuple(deepcopy(p).eval().requires_grad_(False) for p in historical_policies)
    if opponent_lineup is not None and "historical" in opponent_lineup and not historical:
        raise ValueError("historical lineup requires a frozen policy pool")
    if baseline == "greedy_no_trade" and historical and opponent_lineup is None:
        raise ValueError(
            "greedy_no_trade with historical policies requires an explicit opponent_lineup"
        )
    if planner_candidate:
        if directed_v9:
            planner_type = v9_policy_type(candidate)
            planner_options = {}
        else:
            from .planner import PlannerPolicy, RivalResponsePlanner

            planner_type = RivalResponsePlanner if rival_purchases else PlannerPolicy
            planner_options = {
                "bank_settlement": bank_settlement,
                "learned_trades": None if planner_pricing is None else planner_pricing == "learned",
                "waiting_cost": waiting_cost,
                "fourth_seat_road_grant": fourth_seat_road_grant,
            }

        planner = planner_type(**planner_options)
        report_grant = candidate == "planner" and planner._grant_opening is not None
        planner_identity = planner.identity
        planner_trade_identity = planner.trade_identity

        corrected_topology = True
    opponent_identities = {}
    for name in set(opponents):
        if name in V9_PRESETS:
            opponent = v9_policy_type(name)()
            opponent_identities[name] = opponent.identity + "+" + opponent.trade_identity
        elif name in DYNAMIC_V9_BASES:
            opponent_identities[name] = dynamic_v9_identity(name)
        elif name == "greedy_no_trade":
            opponent_identities[name] = GreedyNoTrade().identity
        elif name in COMPACT256_SELECTORS:
            opponent_identities[name] = "compact256-native"
        elif name in (*NATIVE_IDS, HUMAN_PROXY, LANZENBRECHER, *external_policies):
            opponent_identities[name] = name
    greedy_candidate = isinstance(policy, GreedyNoTrade) or candidate == "greedy_no_trade"
    identity = (
        "native_reference"
        if _native_focal_identity is not None
        else "greedy_no_trade"
        if greedy_candidate
        else "graph"
        if policy is not None
        else candidate
    )
    action_mode = (
        "native_original_root_order"
        if _native_focal_identity is not None
        else "deterministic_greedy_no_trade"
        if greedy_candidate
        else "deterministic_planner"
        if planner_candidate or v9_candidate
        else "colonist_public_view"
        if browser_candidate
        else "native_compact256_fair"
        if compact_candidate
        else "deterministic_neural"
        if neural_candidate
        else ("deterministic" if deterministic else "stochastic")
        if policy is not None
        else ("seeded_" + candidate)
    )
    external_rng = (random.getstate(), np.random.get_state(), torch.get_rng_state())
    modes = [(module, module.training) for module in policy.modules()] if policy is not None else []
    finished = []
    interrupted = None
    expired = False
    active_game = ExitStack()
    active_policy = ExitStack()
    neural_actor = None
    runtime = compact_identity() if compact_table else None
    try:
        if neural_candidate:
            from .neural_policy import load_policy

            neural_actor = load_policy()
        if policy is not None:
            policy.eval()
        for game_index, (board_seed, seat) in enumerate(schedule):
            if deadline is not None and time.monotonic() >= deadline:
                expired = True
                break
            action_seed = (board_seed * 4 + seat) % (2**63)
            torch.manual_seed(action_seed)
            random.seed(action_seed)
            np.random.seed(action_seed % (2**32))
            game_factory = corrected_game if corrected_topology else FourPlayerGame
            env = game_factory(
                max_steps=max_game_steps,
                **({"public_bank_and_discards": True} if counter_market else {}),
            )
            env.cache_observations = not has_native
            forecast_seats = {
                (seat + offset) % 4
                for offset, name in enumerate((candidate, *(opponent_lineup or (baseline,) * 3)))
                if name in HAND_FORECAST_PRESETS
            }
            if forecast_seats:
                env.reset(seed=board_seed, forecast_seats=forecast_seats)
            else:
                env.reset(seed=board_seed)
            game_started = time.perf_counter()
            if corrected_topology:
                require_corrected_game(env)
            if browser_candidate:
                from .v13_1.panel import invitation_results, panel_seat

                browser_actor = active_policy.enter_context(panel_seat(candidate, seat))
            driver = game_driver(
                env,
                seat,
                board_seed,
                historical,
                baseline=baseline,
                reject_trades=reject_trades,
                opponent_lineup=opponent_lineup,
                allow_native=True,
                planner_trade_timing=planner_trade_timing,
                **({"public_market_actor": neural_actor} if neural_candidate else {}),
                **({"public_market_actor": browser_actor} if browser_candidate else {}),
                **({"compact256": True} if compact_table else {}),
                **({"public_counter_market": True} if counter_market else {}),
            )
            if lanzen_table or catanrl_table:
                active_game.callback(driver.close)
            actor, native_focal = (browser_actor, None) if browser_candidate else _start_focal_player(
                driver, env, seat, board_seed, candidate, policy,
                native_identity=_native_focal_identity,
                neural_actor=neural_actor,
                compact_candidate=compact_candidate,
                dynamic_factory=dynamic_v9_player if v9_candidate else None,
                planner_factory=planner_type if planner_candidate else None,
                planner_options=planner_options if planner_candidate else None,
            )
            memory = None
            phases, kinds = Counter(), Counter()
            settlement_claims = []
            latency = []
            discard_latency = []
            decisions = non_forced = 0
            result = None
            while result is None or not (result.terminated or result.truncated):
                if deadline is not None and time.monotonic() >= deadline:
                    expired = True
                    break
                if planner_trades:
                    driver.maybe_offer(deadline=deadline, focal_policy=actor)
                elif not no_offers:
                    driver.maybe_offer(deadline=deadline)
                if deadline is not None and time.monotonic() >= deadline:
                    expired = True
                    break
                # Offers consume a simulator version without setting its step
                # result's truncation flag. Do not apply one extra action.
                if env.version >= max_game_steps:
                    break
                view = driver.view
                if deadline is not None and time.monotonic() >= deadline:
                    expired = True
                    break
                if view.player_id == seat:
                    start = time.perf_counter()
                    if native_focal is not None:
                        action = native_focal.select_action()
                    elif (
                        reject_trades
                        and not greedy_candidate
                        and view.context.kind == "TRADE_RESPONSE"
                    ):
                        action = next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
                        if policy is not None:
                            with torch.no_grad():
                                if deadline is not None and time.monotonic() >= deadline:
                                    expired = True
                                    break
                                memory = policy(view, memory).memory.detach()
                    elif policy is not None:
                        if deadline is not None and time.monotonic() >= deadline:
                            expired = True
                            break
                        action, memory = actor.act(view, memory, deterministic=deterministic)
                    else:
                        if deadline is not None and time.monotonic() >= deadline:
                            expired = True
                            break
                        action = actor.select_action(view) if greedy_candidate else actor.act(view)
                    latency.append(time.perf_counter() - start)
                    if group_market_candidate and view.context.kind == "DISCARD":
                        discard_latency.append(latency[-1])
                    decisions += 1
                    non_forced += int(len(view.legal_actions) > 1)
                    phases[view.context.kind] += 1
                    kinds[action.kind] += 1
                    if (
                        v9_candidate and view.context.kind == "PLAY_TURN"
                        and action.kind == "BUILD_SETTLEMENT"
                    ):
                        races = contests(view, {action.target})
                        threat = None
                        if races:
                            threat = "direct" if races[0].direct_threat else "one_road"
                        settlement_claims.append({
                            "turn": view.context.turn_number, "site": action.target, "threat": threat,
                        })
                else:
                    action = driver.opponent_action(deadline=deadline)
                if deadline is not None and time.monotonic() >= deadline:
                    expired = True
                    break
                if planner_trade_timing == "single":
                    result = driver.step(action)
                else:
                    # Reuse the public context selected before the final deadline check.
                    result = driver.step(action, context=view.context)
                if on_candidate_step is not None and view.player_id == seat:
                    on_candidate_step(
                        CandidatePublicStep(
                            before=view,
                            action=action,
                            after=env.observe(seat),
                            terminated=result.terminated,
                            truncated=result.truncated,
                        )
                    )
            if expired:
                interrupted = {
                    "board_seed": board_seed,
                    "seat": seat,
                    "steps": env.version,
                    "learner_decisions": decisions,
                    "non_forced_decisions": non_forced,
                    "phase_counts": dict(phases),
                    "action_kind_counts": dict(kinds),
                    **_latency_summary(latency),
                    **_native_game_metrics(driver, native_focal),
                }
                break
            # A final offer can reach the cap before another StepResult exists.
            terminated = bool(result is not None and result.terminated)
            truncated = bool(result is not None and result.truncated) or (
                env.version >= max_game_steps and not terminated
            )
            winner = result.winner if result is not None else None
            # The completed receipt belongs in the game row. Release the
            # abort callback first so a reporting error cannot close it twice.
            browser_stats = {}
            if browser_candidate:
                browser_stats = {
                    "strategy_changes": dict(actor.changes),
                    "invitation_results": invitation_results(driver.market.history, seat),
                    "buyer_calls": len(actor.buyer_seconds),
                    **_latency_summary(actor.buyer_seconds, phase="buyer"),
                    "third_site_roll": actor.third_site_roll,
                    "stranded_rolls_before_third_site": actor.stranded_rolls,
                }
                if winner is not None:
                    browser_stats["colonist_receipt"] = actor.policy.finish_game(winner)
            active_game.pop_all()
            lanzen_diagnostics = driver.close(winner) if lanzen_table or catanrl_table else {}
            active_policy.close()
            # Private simulator diagnostics are read only after the game has ended.
            row = {
                **browser_stats,
                "gameplay_latency_seconds": time.perf_counter() - game_started,
                **({"hand_tracker": env.forecast_metrics()} if forecast_seats else {}),
                "game": game_index,
                "board_seed": board_seed,
                "seat": seat,
                "won": (
                    winner == seat if terminated and not truncated and winner is not None else None
                ),
                "winner": winner,
                "victory_points": env._actual_vp()[seat],
                "terminated": terminated,
                "truncated": truncated,
                "steps": env.version,
                "trade_responses": driver.trade_responses,
                "offers": driver.offers,
                **({"lanzenbrecher": lanzen_diagnostics} if lanzen_diagnostics else {}),
                **(driver.market_metrics() if group_market_candidate or counter_market else {}),
                **(_latency_summary(driver.focal_quote_seconds, phase="quote")
                   if group_market_candidate else {}),
                **({"neural_inference": actor.diagnostics()} if neural_candidate else {}),
                **({"settlement_claims": settlement_claims} if v9_candidate else {}),
                **({"research_changes": dict(actor.stock.research_changes)}
                   if v9_candidate and hasattr(actor.stock, "research_changes") else {}),
                **({"trade_changes": dict(actor.research_changes)}
                   if v9_candidate and hasattr(actor, "research_changes") else {}),
                **({"rival_purchase_changes": dict(actor.changes)} if rival_purchases else {}),
                **({"waiting_cost_decision": actor.waiting_cost_decision} if waiting_cost else {}),
                **(
                    {
                        "fourth_seat_grant_decision": (
                            asdict(actor.road_grant_decision) if actor.road_grant_decision else None
                        ),
                        "fourth_seat_grant_fallback": actor.road_grant_fallback,
                    }
                    if planner_candidate and report_grant
                    else {}
                ),
                **(
                    {
                        "focal_offers": driver.focal_offers,
                        "focal_offers_accepted": driver.focal_offers_accepted,
                    }
                    if planner_trades
                    else {}
                ),
                "learner_decisions": decisions,
                "non_forced_decisions": non_forced,
                "phase_counts": dict(phases),
                "action_kind_counts": dict(kinds),
                **_latency_summary(latency),
                **(_latency_summary(discard_latency, phase="discard") if group_market_candidate else {}),
                **_native_game_metrics(driver, native_focal),
            }
            finished.append((row, latency))
            if on_game_end is not None:
                # Observers receive only final diagnostic primitives, detached
                # from the rows used for strict block statistics. Keep this in
                # the restoration boundary so persistence errors propagate safely.
                on_game_end(deepcopy(row))
    finally:
        try:
            with active_policy:
                active_game.close()
        finally:
            random.setstate(external_rng[0])
            np.random.set_state(external_rng[1])
            torch.set_rng_state(external_rng[2])
            for module, training in modes:
                module.training = training
            if neural_actor is not None:
                neural_actor.close()
    seats_by_board = {}
    for row, _ in finished:
        seats_by_board.setdefault(row["board_seed"], set()).add(row["seat"])
    complete_seeds = [seed for seed in board_seeds if seats_by_board.get(seed) == {0, 1, 2, 3}]
    selected, partial = [], []
    selected_latency = []
    for row, latency in finished:
        if strict_blocks and row["board_seed"] not in complete_seeds:
            partial.append(row)
        else:
            selected.append(row)
            selected_latency.extend(latency)
    games = len(selected)
    wins = sum(row["won"] is True for row in selected)
    resolved_games = sum(row["won"] is not None for row in selected)
    unresolved_games = games - resolved_games
    # Strict benchmarks do not estimate wins from a censored subset of games.
    win_metrics_defined = not strict_blocks or (games > 0 and unresolved_games == 0)
    phase_counts, action_counts = Counter(), Counter()
    for row in selected:
        phase_counts.update(row["phase_counts"])
        action_counts.update(row["action_kind_counts"])
    return {
        "status": "incomplete" if expired else "complete",
        "incomplete_reason": "deadline" if expired else None,
        "requested_board_seeds": list(board_seeds),
        "completed_board_seeds": complete_seeds,
        "requested_games": len(schedule),
        "games": games,
        "finished_games": len(finished),
        "aggregation_scope": "complete_blocks" if strict_blocks else "finished_games",
        "wins": wins,
        "resolved_games": resolved_games,
        "unresolved_games": unresolved_games,
        "win_rate_reporting": (
            "strict_all_games_resolved" if strict_blocks else "legacy_truncations_as_losses"
        ),
        "win_rate_denominator": games if win_metrics_defined else None,
        "win_rate": (wins / games if games else 0.0) if win_metrics_defined else None,
        "win_rate_ci95_nominal_wilson": (_wilson(wins, games) if win_metrics_defined else None),
        "confidence_interval_note": "Nominal Wilson interval; games sharing a board are dependent.",
        "mean_victory_points": (
            sum(row["victory_points"] for row in selected) / games if games else 0.0
        ),
        "victory_points_note": (
            "Observed endpoint victory points, including truncations; not final-game competence."
        ),
        "truncations": sum(row["truncated"] for row in selected),
        "terminations": sum(row["terminated"] for row in selected),
        "trade_responses": sum(row["trade_responses"] for row in selected),
        "offers": sum(row["offers"] for row in selected),
        "learner_decisions": sum(row["learner_decisions"] for row in selected),
        "non_forced_decisions": sum(row["non_forced_decisions"] for row in selected),
        "phase_counts": dict(phase_counts),
        "action_kind_counts": dict(action_counts),
        **_latency_summary(selected_latency),
        "candidate": identity,
        "action_mode": action_mode,
        **({"candidate_identity": neural_actor.identity} if neural_candidate else {}),
        **({"candidate_identity": runtime} if compact_candidate else {}),
        **({"compact256_runtime": runtime} if compact_table else {}),
        **(
            {
                "candidate_identity": dynamic_v9_identity(candidate),
                **{
                    key: sum(row[key] for row in selected)
                    for key in (
                        "focal_multi_recipient_offers", "focal_broadcast_offers",
                        "focal_followup_offers", "focal_multi_deal_turns",
                    )
                },
            }
            if v9_candidate
            else {}
        ),
        **(
            {
                "focal_role": "native_reference",
                "focal_identity": _native_focal_identity,
                "evaluation_only": True,
                "training_labels_allowed": False,
            }
            if _native_focal_identity is not None
            else {}
        ),
        **({"candidate_identity": GreedyNoTrade().identity} if greedy_candidate else {}),
        **(
            {
                "candidate_identity": planner_identity
                + (f"+{planner_trade_identity}" if planner_trades else "")
                + (f"+{planner_trade_timing}" if planner_trade_timing != "single" else "")
            }
            if planner_candidate
            else {}
        ),
        **(
            {
                "focal_offers": sum(row["focal_offers"] for row in selected),
                "focal_offers_accepted": sum(row["focal_offers_accepted"] for row in selected),
            }
            if planner_trades
            else {}
        ),
        **(
            {"baseline_identity": opponent_identities[baseline]}
            if opponent_lineup is None and baseline in opponent_identities
            else {}
        ),
        **(
            {
                "opponent_lineup_identities": [
                    opponent_identities.get(name) for name in opponent_lineup
                ]
            }
            if opponent_lineup is not None and opponent_identities
            else {}
        ),
        **(
            {
                "native_protocol": {
                    "information_regime": (
                        "privileged_native_focal_reference_vs_declared_background"
                        if _native_focal_identity is not None
                        else "public_only_candidate_vs_privileged_native_opponents"
                    ),
                    "domestic_trades": "disabled_all_seats",
                    "discard_adapter": "native_random_bulk_to_per_card",
                    "trade_adapter": "reject_synthetic_trade_response",
                    "full_rule_equivalence": False,
                    "planning_seed_formula": (
                        "board_seed * 97 + native_seat"
                        if _native_focal_identity is not None
                        else "board_seed * 97 + opponent_seat"
                    ),
                    "deadline_enforcement": "between_decisions; external_worker_hard_cap_required",
                    "search_nodes": None,
                }
            }
            if has_native
            else {}
        ),
        "deterministic": deterministic,
        "baseline": baseline,
        "opponent_lineup": list(opponent_lineup) if opponent_lineup is not None else None,
        "reject_trades": reject_trades,
        "no_offers": no_offers or has_native,
        "max_game_steps": max_game_steps,
        "outcomes": selected,
        "partial_outcomes": partial,
        "interrupted_game": interrupted,
    }


def _start_focal_player(
    driver, env, seat, board_seed, candidate, policy, *,
    native_identity, neural_actor, compact_candidate, dynamic_factory,
    planner_factory, planner_options,
):
    if native_identity is not None:
        native = NativeOpponentRunner(
            env, seat, native_identity, planning_seed=board_seed * 97 + seat,
        )
        return None, native
    if neural_actor is not None:
        neural_actor.begin_game()
        return neural_actor, None
    if compact_candidate:
        return driver.compact256_seat(seat), None
    if dynamic_factory is not None:
        return dynamic_factory(candidate), None
    if planner_factory is not None:
        return planner_factory(**planner_options), None
    if policy is not None:
        return policy, None
    if candidate == "greedy_no_trade":
        return GreedyNoTrade(), None
    factory = HeuristicPolicy if candidate == "heuristic" else RandomPolicy
    return factory(board_seed + 31 + seat), None


def _native_game_metrics(driver, native_focal=None):
    result = {}
    if getattr(driver, "native_opponents", None):
        result["native_opponents"] = [
            {"metadata": runner.metadata(), "metrics": runner.metrics()}
            for _, runner in sorted(driver.native_opponents.items())
        ]
    if native_focal is not None:
        for background in result.get("native_opponents", ()):
            background["metadata"] = {
                **background["metadata"],
                "seat_role": "background_opponent",
                "information_regime": "privileged_native_focal_reference_vs_declared_background",
            }
        result["native_focal"] = {
            "metadata": {
                **native_focal.metadata(),
                "seat_role": "focal_reference",
                "information_regime": "privileged_native_focal_reference_vs_declared_background",
            },
            "metrics": native_focal.metrics(),
        }
    return result


def _latency_summary(seconds, *, phase="decision"):
    return {
        f"{phase}_latency_ms_mean": 1000 * float(np.mean(seconds)) if seconds else 0.0,
        f"{phase}_latency_ms_p95": 1000 * float(np.percentile(seconds, 95)) if seconds else 0.0,
    }


def _paired_rows(result):
    if result.get("status", "complete") != "complete" or result.get("partial_outcomes"):
        raise ValueError("paired comparison requires complete evaluation results")
    rows = {}
    for row in result["outcomes"]:
        seed, seat = row["board_seed"], row["seat"]
        if type(seed) is not int or type(seat) is not int or seat not in range(4):
            raise ValueError("pair keys require integer board seeds and seats 0..3")
        key = (seed, seat)
        if key in rows:
            raise ValueError("duplicate board/seat pair")
        if (
            row.get("truncated", False)
            or row.get("terminated") is False
            or ("winner" in row and row["winner"] is None)
            or row["won"] is None
        ):
            raise ValueError("paired comparison requires resolved, non-truncated outcomes")
        if type(row["won"]) is not bool or not isinstance(row["victory_points"], (int, float)):
            raise ValueError("invalid paired outcome")
        if not math.isfinite(row["victory_points"]):
            raise ValueError("paired victory points must be finite")
        rows[key] = row
    seeds = {seed for seed, _ in rows}
    if not rows or set(rows) != {(seed, seat) for seed in seeds for seat in range(4)}:
        raise ValueError("missing pairs: every board requires all four seats")
    return rows


def paired_block_summary(reference: dict, candidate: dict) -> dict:
    """Board-averaged candidate-minus-reference differences; reject censored games."""
    reference_rows, candidate_rows = _paired_rows(reference), _paired_rows(candidate)
    if reference_rows.keys() != candidate_rows.keys():
        raise ValueError("missing matching board/seat pairs between results")
    boards = []
    for seed in sorted({seed for seed, _ in reference_rows}):
        pairs = [(reference_rows[seed, seat], candidate_rows[seed, seat]) for seat in range(4)]
        boards.append(
            {
                "board_seed": seed,
                "win_rate_difference": sum(int(c["won"]) - int(r["won"]) for r, c in pairs) / 4,
                "mean_victory_points_difference": sum(
                    c["victory_points"] - r["victory_points"] for r, c in pairs
                )
                / 4,
            }
        )
    return {
        "paired_boards": len(boards),
        "paired_games": len(reference_rows),
        "boards": boards,
        "win_rate_difference": sum(b["win_rate_difference"] for b in boards) / len(boards),
        "mean_victory_points_difference": sum(b["mean_victory_points_difference"] for b in boards)
        / len(boards),
        "comparison_note": "Descriptive board-level differences; no significance claim.",
    }
