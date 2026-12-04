"""Experimental Army policy that prices v8's executed purchases over four own turns."""

import argparse
import json
from copy import deepcopy
from dataclasses import asdict, replace
from importlib import import_module
from pathlib import Path
from statistics import fmean

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy

native = import_module("docs.experiments.army-purchase-continuations.candidate")
prior = native.ARMY
KNIGHT_WORLDS = 32


def public_world(view, seed, face):
    """Use the four trading policies that generated the archived Army continuations."""
    driver, _, tape = native.public_world(view, seed, face)
    driver.policies = {seat: PlannerPolicy(exact_trades=False) for seat in driver.policies}
    return driver, PlannerPolicy(exact_trades=False), tape


def _play(world, actor, choice, target):
    driver, _, tape = world
    view = driver.view
    seat = view.player_id
    start = view.context.turn_number
    limit = start + native.CHECKPOINT
    move = next(
        a
        for a in view.legal_actions
        if a.kind == choice and (choice == native.BUY or a.target == target)
    )
    checkpoints = []
    first_site = first_city = first_claim = prior.TURNS + 1
    initial_holder = view.players[seat].has_largest_army
    for _ in range(5000):
        offset = view.context.turn_number - start
        outcome = tape.step(driver, view, move)
        if outcome.truncated:
            raise RuntimeError("incomplete four-turn Army continuation")
        after = outcome.observation
        own_turn = offset // 4
        if view.player_id == seat:
            if move.kind == native.SITE and move.target == target:
                first_site = min(first_site, own_turn)
            if move.kind == "BUILD_CITY":
                first_city = min(first_city, own_turn)
        holds = after.players[seat].has_largest_army
        if holds and not initial_holder:
            first_claim = min(first_claim, own_turn)
        if outcome.terminated:
            if outcome.winner is None:
                raise RuntimeError("Army continuation ended without a winner")
            margin = view.rules.victory_points * (1 if outcome.winner == seat else -1)
            checkpoints.extend([(margin, holds)] * (prior.TURNS + 1 - len(checkpoints)))
            break
        if after.context.turn_number > view.context.turn_number:
            if offset % 4 == 0:
                points = driver.env._actual_vp()
                lead = points[seat] - max(v for i, v in enumerate(points) if i != seat)
                checkpoints.append((lead, holds))
            if after.context.turn_number > limit:
                break
        driver.maybe_offer(focal_policy=actor)
        view = driver.view
        move = actor.act(view) if view.player_id == seat else driver.opponent_action()
    else:
        raise RuntimeError("four-turn Army continuation exceeded the action budget")
    if len(checkpoints) != prior.TURNS + 1:
        raise RuntimeError("missing own-turn checkpoint")
    return {
        "utility": fmean(lead for lead, _ in checkpoints),
        "site": first_site <= prior.TURNS,
        "city": first_city <= prior.TURNS,
        "claimed": first_claim <= prior.TURNS,
        "held_checkpoints": fmean(held for _, held in checkpoints),
        "held_at_end": checkpoints[-1][1],
        "focal_finished": outcome.terminated and outcome.winner == seat,
        "rival_finished": outcome.terminated and outcome.winner != seat,
        "first_new_army_own_turn_capped_5": first_claim,
        "first_site_own_turn_capped_5": first_site,
        "first_city_own_turn_capped_5": first_city,
        "rival_finish_table_turn_capped_17": offset
        if outcome.terminated and outcome.winner != seat
        else 17,
    }


def price_army_race(view, target, base_price=None, *, focal_policy=None):
    """Reprice the Knight component. A standalone observation starts with v8's root decision."""
    base = native.price_waiting_cost(view, target) if base_price is None else base_price
    if base is None:
        return None
    old = prior.price_army_race(view, target, base)
    if not old.evaluated:
        return old
    if focal_policy is None:
        focal_policy = PlannerPolicy(exact_trades=False)
        root_action = focal_policy.act(view)
        if root_action.kind != native.SITE or root_action.target != target:
            # A saved menu omits planning memory, but the caller supplied the
            # deferred vertex. Replay the root with that destination as v8's
            # tie-breaker. Future purchases still use v8's ordinary policy.
            focal_policy = PlannerPolicy(exact_trades=False)
            focal_policy.destination_plan.remember(target, ())
            focal_policy.act(view)
    else:
        focal_policy = deepcopy(focal_policy)
        focal_policy._waiting_cost = False
        focal_policy._priced_purchase = None
        focal_policy.waiting_cost_decision = None
    public_id = json.dumps(asdict(view), sort_keys=True, separators=(",", ":"))
    seed = native._seed("army-site-recovery-v1", public_id, target)
    rows = {"card": [], "settlement": []}
    for index in range(KNIGHT_WORLDS):
        try:
            world = public_world(view, native._seed(seed, index), "KNIGHT")
        except ValueError:
            # No native estimate is available. Keep the two-turn base decision.
            values = native._dict(base)
            return replace(
                old,
                evaluated=False,
                buy_card=values["buy_card"],
                margin=values["margin"],
                card_value=values["card_value"],
                original_knight_margin=None,
                four_turn_knight_margin=None,
                settlement_followup=None,
                lines={},
            )
        rows["card"].append(_play(deepcopy(world), deepcopy(focal_policy), native.BUY, target))
        rows["settlement"].append(_play(world, deepcopy(focal_policy), native.SITE, target))
    lines = {}
    for arm, results in rows.items():
        line = {k: fmean(row[k] for row in results) for k in results[0]}
        line["site_by_own_turn"] = [
            fmean(row["first_site_own_turn_capped_5"] <= turn for row in results)
            for turn in range(prior.TURNS + 1)
        ]
        lines[arm] = line
    dynamic = lines["card"]["utility"] - lines["settlement"]["utility"]
    # The base already priced every card face. Replace its Knight margin once.
    card_value = native._dict(base)["card_value"] + old.knight_probability * (
        dynamic - old.original_knight_margin
    )
    margin = card_value - old.settle_value
    return replace(
        old,
        buy_card=margin > prior.CUTOFF,
        margin=margin,
        card_value=card_value,
        four_turn_knight_margin=dynamic,
        settlement_followup="v8",
        lines=lines,
    )


class ArmyRacePlanner(PlannerPolicy):
    def __init__(self):
        super().__init__(waiting_cost=True, exact_trades=False)
        self.identity += "+army-site-recovery"

    def _price_settlement(self, view, site, prior_target):
        ordinary = super()._price_settlement(view, site, prior_target)
        record = self.waiting_cost_decision
        if record is None or record["price"] is None:
            return ordinary
        # The one-off purchase has already been priced. Clones retain the focal
        # seat's funding and destination memory and resume ordinary v8 play.
        price = price_army_race(view, site.target, record["price"], focal_policy=self)
        selected = (
            next(a for a in view.legal_actions if a.kind == native.BUY) if price.buy_card else site
        )
        record["army_price"] = asdict(price)
        record["selected"] = {"kind": selected.kind, "target": selected.target}
        self._priced_purchase = view, selected
        return selected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--observation", type=Path, required=True, help="versioned player observation JSON"
    )
    parser.add_argument("--site", type=int, required=True)
    args = parser.parse_args()
    view = view_from_dict(json.loads(args.observation.read_text()))
    quote = price_army_race(view, args.site)
    if quote is None:
        parser.exit(
            1, "The observation has no eligible settlement and card purchase at this site.\n"
        )
    print(json.dumps(asdict(quote), indent=2, allow_nan=False))
