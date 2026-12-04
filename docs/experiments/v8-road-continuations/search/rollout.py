"""Choose between two safe Longest Road claims using paired public native rollouts."""

import hashlib
import importlib.util
import json
import random
import sys
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
PREVIOUS = EXP / "v8-tactical-decisions/roads"
sys.path.insert(0, str(PREVIOUS))
from completed_funding import CompletedFunding

from colonist_rl.planner import PlannerPolicy

BUILDER = EXP / "army-purchase-continuations/candidate.py"
spec = importlib.util.spec_from_file_location("world_builder_for_award_search", BUILDER)
worlds = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = worlds
spec.loader.exec_module(worlds)

WORLDS = 4
OWN_TURNS = 5
MARGIN = 0.5


def digest(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def branch(snapshot, edge, site, expected_length):
    driver, player, tape = deepcopy(snapshot)
    seat = driver.view.player_id
    start = driver.view.context.turn_number
    initial = digest(
        {
            "hands": [driver.env._hand(q) for q in range(4)],
            "deck": driver.env.game.state.development_listdeck,
        }
    )
    settled = False
    for step in range(2500):
        if step:
            driver.maybe_offer(focal_policy=player)
        view = driver.view
        if step == 0:
            # Initialize ordinary v8's one-seat memory on this reconstructed menu.
            proposed = player.act(view)
            root_stock = [proposed.kind, proposed.target]
            action = next(
                a for a in view.legal_actions if a.kind == "BUILD_ROAD" and a.target == edge
            )
        elif view.player_id == seat:
            action = player.act(view)
        else:
            action = driver.opponent_action()
        assert any(action is a for a in view.legal_actions)
        settled |= (
            view.player_id == seat and action.kind == "BUILD_SETTLEMENT" and action.target == site
        )
        result = tape.step(driver, view, action)
        after = result.observation
        if result.truncated:
            raise ValueError("public continuation truncated")
        if not step and (
            not after.players[seat].has_longest_road
            or after.players[seat].longest_road != expected_length
        ):
            raise ValueError("public root road did not reproduce immediate award")
        if result.terminated or after.context.turn_number >= start + 4 * OWN_TURNS:
            points = [p.victory_points for p in after.players]
            winner = result.winner if result.terminated else None
            if result.terminated:
                assert (
                    winner in range(4)
                    and driver.env._actual_vp()[winner] >= view.rules.victory_points
                )
            else:
                assert after.context.turn_number == start + 4 * OWN_TURNS
            lead = points[seat] - max(v for q, v in enumerate(points) if q != seat)
            utility = (10 if winner == seat else -10) if result.terminated else lead
            receipt = {
                "visible_points": points,
                "lead": lead,
                "value": utility,
                "terminal_winner": winner,
                "turn": after.context.turn_number,
                "holds": after.players[seat].has_longest_road,
                "site": settled,
                "fresh_stock": root_stock,
            }
            return receipt, initial, tape.rolls
    raise ValueError("public continuation exceeded action bound")


def search(view, stock, alternative, site, length):
    # The simulator seeds Python globals during reconstruction. Leave live match randomness intact.
    python_rng, np_rng = random.getstate(), np.random.get_state()
    root = digest(asdict(view))
    output = {"observation": root, "worlds": [], "errors": [], "margin": None}
    try:
        for i in range(WORLDS):
            seed = worlds._seed("award-fifth-turn-v1", root, i)
            try:
                world = worlds.public_world(view, seed)
                old, initial, dice = branch(world, stock, site, length)
                new, other, other_dice = branch(world, alternative, site, length)
                assert initial == other and all(a == b for a, b in zip(dice, other_dice))
                output["worlds"].append(
                    {
                        "index": i,
                        "seed": seed,
                        "sampled_holdings_deck_hash": initial,
                        "future_seed": world[2].seed,
                        "stock": old,
                        "site_edge": new,
                    }
                )
            except ValueError as exc:
                output["errors"].append({"index": i, "seed": seed, "why": str(exc)})
        if len(output["worlds"]) == WORLDS:
            output["margin"] = (
                sum(w["site_edge"]["value"] - w["stock"]["value"] for w in output["worlds"])
                / WORLDS
            )
        return output
    finally:
        random.setstate(python_rng)
        np.random.set_state(np_rng)


class PublicRoadSearch(CompletedFunding):
    def __init__(self, *, shadow=False):
        super().__init__(shadow=True)
        self.passive = shadow
        self.searched = False

    def act(self, view):
        if self.searched:
            return PlannerPolicy.act(self, view)
        stock = super().act(view)
        if not self.menus or self.menus[-1]["version"] != view.context.version:
            return stock
        root = self.menus[-1]
        if root["status"] != "switch":
            return stock
        self.searched = True
        edge, site = root["selected"], root["target"]
        root.update(
            site_edge=edge, site_forecast=site, selected=stock.target, status="search_kept_stock"
        )
        root.pop("target")
        cost = search(view, stock.target, edge, site, root["length"])
        root["search"] = cost
        self.stats["search_menus"] += 1
        if cost["margin"] is None:
            self.stats["failed_search"] += 1
            root["status"] = "world_unavailable"
            return stock
        self.stats["priced_search"] += 1
        if cost["margin"] < MARGIN:
            return stock
        root.update(status="switch", selected=edge, target=site)
        if self.passive:
            return stock
        self.stats["fired"] += 1
        self.decisions.append(root)
        return next(a for a in view.legal_actions if a.kind == "BUILD_ROAD" and a.target == edge)
